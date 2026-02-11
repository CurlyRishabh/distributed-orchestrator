"""
Redis-backed token bucket rate limiter. Workers must acquire a token before calling LLM APIs.
"""
import time
from typing import Optional

import redis

from config.settings import settings

# Lua script: atomically refill bucket and consume one token if available.
# KEYS[1]=tokens key, KEYS[2]=timestamp key
# ARGV[1]=now (unix time), ARGV[2]=refill per second, ARGV[3]=capacity
ACQUIRE_SCRIPT = """
local tokens = tonumber(redis.call('GET', KEYS[1]))
if tokens == nil then tokens = tonumber(ARGV[3]) end
local last = tonumber(redis.call('GET', KEYS[2]))
if last == nil then last = 0 end
local now = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local capacity = tonumber(ARGV[3])
local delta = math.max(0, now - last)
tokens = math.min(capacity, tokens + delta * refill_rate)
if tokens >= 1 then
  redis.call('SET', KEYS[1], tokens - 1)
  redis.call('SET', KEYS[2], now)
  return 1
else
  return 0
end
"""


def _redis_client() -> redis.Redis:
    return redis.from_url(settings.redis_url, decode_responses=True)


def acquire(
    key: str = "llm:openai",
    *,
    max_wait_seconds: float = 60.0,
    poll_interval: float = 0.5,
) -> bool:
    """
    Consume one token from the bucket for the given key. Blocks up to max_wait_seconds
    by polling until a token is available. Returns True if a token was acquired.
    """
    r = _redis_client()
    tokens_key = f"ratelimit:{key}:tokens"
    ts_key = f"ratelimit:{key}:ts"
    capacity = settings.rate_limit_capacity
    refill = settings.rate_limit_refill_per_second
    script = r.register_script(ACQUIRE_SCRIPT)
    deadline = time.monotonic() + max_wait_seconds
    while True:
        now = time.time()
        if script(keys=[tokens_key, ts_key], args=[now, refill, capacity]):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_interval)
