"""
Rate Limiting using Token Bucket Algorithm with Redis.
Prevents API abuse and ensures fair usage.
"""

import time
import json
import logging
from typing import Tuple

from .redis_client import redis_client

logger = logging.getLogger(__name__)


class TokenBucketRateLimiter:
    """
    Token Bucket Rate Limiter using Redis.
    
    Algorithm:
    - Each user has a bucket with tokens
    - Tokens refill at a constant rate
    - Each request consumes tokens
    - If no tokens available, request is rate limited
    
    Benefits:
    - Allows burst traffic
    - Fair for all users
    - Distributed (works across multiple instances)
    """
    
    def __init__(
        self,
        capacity: int = 10,
        refill_rate: float = 1.0,
        window: int = 60
    ):
        """
        Initialize rate limiter.
        
        Args:
            capacity: Maximum tokens in bucket (burst capacity)
            refill_rate: Tokens added per second
            window: Time window in seconds
        """
        self.redis = redis_client
        self.capacity = capacity
        self.refill_rate = refill_rate
        self.window = window
    
    def _get_bucket_key(self, identifier: str, endpoint: str = "global") -> str:
        """Generate Redis key for rate limit bucket."""
        return f"ratelimit:{endpoint}:{identifier}"
    
    def check_rate_limit(
        self,
        identifier: str,
        endpoint: str = "global",
        cost: int = 1
    ) -> Tuple[bool, dict]:
        """
        Check if request is allowed under rate limit.
        
        Args:
            identifier: User identifier (IP, user_id, etc.)
            endpoint: Endpoint identifier
            cost: Number of tokens to consume
        
        Returns:
            Tuple of (allowed, info_dict)
            - allowed: True if request is allowed
            - info_dict: Rate limit information
        """
        if not self.redis.is_available:
            # If Redis is down, allow request (fail open)
            logger.warning("Redis unavailable, bypassing rate limit")
            return True, {"bypassed": True}
        
        key = self._get_bucket_key(identifier, endpoint)
        current_time = time.time()
        
        try:
            # Get current bucket state
            bucket_data = self.redis.get(key)
            
            if bucket_data:
                bucket = json.loads(bucket_data)
                tokens = bucket["tokens"]
                last_update = bucket["last_update"]
            else:
                # New bucket
                tokens = self.capacity
                last_update = current_time
            
            # Calculate tokens to add based on time elapsed
            time_elapsed = current_time - last_update
            tokens_to_add = time_elapsed * self.refill_rate
            tokens = min(self.capacity, tokens + tokens_to_add)
            
            # Check if enough tokens
            if tokens >= cost:
                # Consume tokens
                tokens -= cost
                allowed = True
                
                # Update bucket
                bucket_data = json.dumps({
                    "tokens": tokens,
                    "last_update": current_time
                })
                self.redis.set(key, bucket_data, ex=self.window * 2)
                
                info = {
                    "allowed": True,
                    "tokens_remaining": int(tokens),
                    "capacity": self.capacity,
                    "reset_time": int(current_time + (self.capacity - tokens) / self.refill_rate)
                }
                
            else:
                # Not enough tokens
                allowed = False
                
                # Calculate retry after
                tokens_needed = cost - tokens
                retry_after = int(tokens_needed / self.refill_rate)
                
                info = {
                    "allowed": False,
                    "tokens_remaining": 0,
                    "capacity": self.capacity,
                    "retry_after": retry_after,
                    "reset_time": int(current_time + (self.capacity / self.refill_rate))
                }
            
            return allowed, info
            
        except Exception as e:
            logger.error(f"Rate limit check failed: {e}")
            # Fail open - allow request if rate limiter fails
            return True, {"error": str(e), "bypassed": True}
    
    def reset_limit(self, identifier: str, endpoint: str = "global") -> bool:
        """
        Reset rate limit for a user.
        
        Args:
            identifier: User identifier
            endpoint: Endpoint identifier
        
        Returns:
            True if successful
        """
        if not self.redis.is_available:
            return False
        
        key = self._get_bucket_key(identifier, endpoint)
        return self.redis.delete(key)


# Preset rate limiters for different endpoints
class RateLimitPresets:
    """Predefined rate limiters for common use cases."""
    
    # Strict: 5 requests per minute
    STRICT = TokenBucketRateLimiter(capacity=5, refill_rate=5/60, window=60)
    
    # Normal: 10 requests per minute
    NORMAL = TokenBucketRateLimiter(capacity=10, refill_rate=10/60, window=60)
    
    # Lenient: 30 requests per minute
    LENIENT = TokenBucketRateLimiter(capacity=30, refill_rate=30/60, window=60)
    
    # Streaming: 5 requests per minute (more expensive)
    STREAMING = TokenBucketRateLimiter(capacity=5, refill_rate=5/60, window=60)


# Global rate limiter instance
rate_limiter = TokenBucketRateLimiter()

