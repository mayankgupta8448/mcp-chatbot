"""
Caching utilities using Redis.
Reduces API calls and improves response times.
"""

import json
import hashlib
import logging
from typing import Any, Optional, Callable
from functools import wraps

from .redis_client import redis_client

logger = logging.getLogger(__name__)


class ResponseCache:
    """
    Response caching layer using Redis.
    
    Caches expensive operations like stock data fetching.
    """
    
    def __init__(self, default_ttl: int = 300):
        """
        Initialize cache.
        
        Args:
            default_ttl: Default TTL in seconds (5 minutes)
        """
        self.redis = redis_client
        self.default_ttl = default_ttl
    
    def _make_key(self, prefix: str, **kwargs) -> str:
        """
        Generate cache key from parameters.
        
        Args:
            prefix: Cache key prefix
            **kwargs: Parameters to hash
        
        Returns:
            Cache key string
        """
        # Sort for consistent keys
        sorted_params = sorted(kwargs.items())
        params_str = json.dumps(sorted_params, sort_keys=True)
        hash_key = hashlib.md5(params_str.encode()).hexdigest()[:16]
        return f"cache:{prefix}:{hash_key}"
    
    def get(self, prefix: str, **kwargs) -> Optional[Any]:
        """
        Get cached value.
        
        Args:
            prefix: Cache key prefix
            **kwargs: Parameters used for key generation
        
        Returns:
            Cached value or None
        """
        if not self.redis.is_available:
            return None
        
        key = self._make_key(prefix, **kwargs)
        value = self.redis.get(key)
        
        if value:
            try:
                logger.debug(f"Cache HIT: {key}")
                return json.loads(value)
            except json.JSONDecodeError:
                logger.warning(f"Failed to decode cached value for {key}")
                return None
        
        logger.debug(f"Cache MISS: {key}")
        return None
    
    def set(
        self,
        prefix: str,
        value: Any,
        ttl: Optional[int] = None,
        **kwargs
    ) -> bool:
        """
        Set cached value with TTL.
        
        Args:
            prefix: Cache key prefix
            value: Value to cache
            ttl: Time to live in seconds
            **kwargs: Parameters used for key generation
        
        Returns:
            True if successful
        """
        if not self.redis.is_available:
            return False
        
        key = self._make_key(prefix, **kwargs)
        ttl = ttl or self.default_ttl
        
        try:
            value_str = json.dumps(value)
            success = self.redis.set(key, value_str, ex=ttl)
            
            if success:
                logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
            
            return success
        except (TypeError, ValueError) as e:
            logger.error(f"Failed to cache value for {key}: {e}")
            return False
    
    def invalidate(self, prefix: str, **kwargs) -> bool:
        """
        Invalidate cache entry.
        
        Args:
            prefix: Cache key prefix
            **kwargs: Parameters used for key generation
        
        Returns:
            True if successful
        """
        if not self.redis.is_available:
            return False
        
        key = self._make_key(prefix, **kwargs)
        success = self.redis.delete(key)
        
        if success:
            logger.debug(f"Cache INVALIDATE: {key}")
        
        return success


def cached(prefix: str, ttl: int = 300):
    """
    Decorator for caching function results.
    
    Args:
        prefix: Cache key prefix
        ttl: Time to live in seconds
    
    Example:
        @cached("stock_price", ttl=300)
        def get_stock_price(symbol: str):
            return fetch_from_api(symbol)
    """
    cache = ResponseCache(default_ttl=ttl)
    
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Try cache first
            cached_value = cache.get(prefix, args=args, kwargs=kwargs)
            if cached_value is not None:
                return cached_value
            
            # Cache miss - call function
            result = func(*args, **kwargs)
            
            # Cache result
            cache.set(prefix, result, ttl=ttl, args=args, kwargs=kwargs)
            
            return result
        
        return wrapper
    
    return decorator


# Global cache instance
response_cache = ResponseCache()

