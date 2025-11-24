"""
Redis Client for Upstash Redis
Handles connection and provides utilities for caching and rate limiting.
"""

import os
import logging
from typing import Optional, Any
from upstash_redis import Redis

logger = logging.getLogger(__name__)


class RedisClient:
    """
    Singleton Redis client for Upstash Redis.
    
    Uses REST API for serverless Redis access.
    """
    
    _instance: Optional['RedisClient'] = None
    _redis: Optional[Redis] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._redis is None:
            self._initialize()
    
    def _initialize(self):
        """Initialize Redis connection using Upstash."""
        try:
            redis_url = os.getenv("UPSTASH_REDIS_REST_URL")
            redis_token = os.getenv("UPSTASH_REDIS_REST_TOKEN")
            
            if not redis_url or not redis_token:
                logger.warning(
                    "Upstash Redis credentials not found. "
                    "Redis features will be disabled."
                )
                return
            
            self._redis = Redis(url=redis_url, token=redis_token)
            
            # Test connection
            self._redis.ping()
            logger.info("✅ Connected to Upstash Redis successfully")
            
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            self._redis = None
    
    @property
    def client(self) -> Optional[Redis]:
        """Get Redis client instance."""
        return self._redis
    
    @property
    def is_available(self) -> bool:
        """Check if Redis is available."""
        return self._redis is not None
    
    def get(self, key: str) -> Optional[str]:
        """Get value from Redis."""
        if not self.is_available:
            return None
        
        try:
            return self._redis.get(key)
        except Exception as e:
            logger.error(f"Redis GET error for key {key}: {e}")
            return None
    
    def set(
        self, 
        key: str, 
        value: str, 
        ex: Optional[int] = None
    ) -> bool:
        """
        Set value in Redis with optional expiration.
        
        Args:
            key: Redis key
            value: Value to store
            ex: Expiration time in seconds
        
        Returns:
            True if successful, False otherwise
        """
        if not self.is_available:
            return False
        
        try:
            if ex:
                self._redis.setex(key, ex, value)
            else:
                self._redis.set(key, value)
            return True
        except Exception as e:
            logger.error(f"Redis SET error for key {key}: {e}")
            return False
    
    def delete(self, key: str) -> bool:
        """Delete key from Redis."""
        if not self.is_available:
            return False
        
        try:
            self._redis.delete(key)
            return True
        except Exception as e:
            logger.error(f"Redis DELETE error for key {key}: {e}")
            return False
    
    def incr(self, key: str) -> Optional[int]:
        """Increment value in Redis."""
        if not self.is_available:
            return None
        
        try:
            return self._redis.incr(key)
        except Exception as e:
            logger.error(f"Redis INCR error for key {key}: {e}")
            return None
    
    def expire(self, key: str, seconds: int) -> bool:
        """Set expiration on key."""
        if not self.is_available:
            return False
        
        try:
            self._redis.expire(key, seconds)
            return True
        except Exception as e:
            logger.error(f"Redis EXPIRE error for key {key}: {e}")
            return False


# Global instance
redis_client = RedisClient()

