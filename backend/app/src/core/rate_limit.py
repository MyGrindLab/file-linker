"""Request rate limits and failed-attempt lockouts, both kept in Redis.

Both are skipped in DEBUG, so local development works without Redis.
"""

import time
import uuid

from fastapi import Request
from redis.asyncio import Redis

from src.core.exceptions import TooManyRequests
from src.core.settings import settings
from src.infrastructure.cache.redis import redis_wrapper


def client_ip(request: Request) -> str:
    """The caller's address.

    Uvicorn resolves X-Forwarded-For itself, and only for the proxies listed in
    FORWARDED_ALLOW_IPS. Never read the header here: the client controls it.
    """
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(
    request: Request, caller: str, limit: int, interval: int
) -> None:
    """Allow `limit` requests per `interval` seconds, per caller and endpoint."""
    if settings.DEBUG:
        return

    redis: Redis = redis_wrapper.redis
    # The route template, not the raw path: otherwise every file id in the URL
    # would get a fresh allowance.
    path = getattr(request.scope.get("route"), "path", request.scope["path"])
    key = f"rate:{caller}:{request.method}:{path}"
    now = time.time()
    member = uuid.uuid4().hex

    # Add first, then count, in one transaction: concurrent requests can't all
    # see the same free slot.
    async with redis.pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, 0, now - interval)
        pipe.zadd(key, {member: now})
        pipe.zcard(key)
        pipe.expire(key, interval)
        _, _, count, _ = await pipe.execute()

    if count > limit:
        await redis.zrem(key, member)
        raise TooManyRequests(
            detail=(
                "Exceeded the allowed number of requests "
                f"({limit}) within {interval} seconds"
            )
        )


class Attempts:
    """Caps guesses at one secret.

    Call `spend()` before checking the secret and `succeed()` once it matched.
    Spending up front means a burst of parallel guesses can't slip through.

    Two counters: a tight one per client IP, and a looser one across all IPs
    against distributed guessing. Without `ip` only the tight one applies.
    """

    def __init__(self, kind: str, target: str, ip: str | None = None) -> None:
        own = f"attempts:{kind}:{target}"
        self._own = f"{own}:{ip}" if ip else own
        self._shared = own if ip else None

    async def spend(self) -> None:
        if settings.DEBUG:
            return

        window = settings.ATTEMPT_WINDOW_SECONDS
        caps = {self._own: settings.ATTEMPT_LIMIT}
        if self._shared:
            caps[self._shared] = settings.ATTEMPT_LIMIT_ALL_IPS

        # One at a time, so an IP that is already locked out stops adding to the
        # shared counter and can't lock everybody else out by hammering.
        for key, cap in caps.items():
            async with redis_wrapper.redis.pipeline(transaction=True) as pipe:
                # Starts the window on the first attempt only. (EXPIRE NX would
                # read better but needs Redis 7.)
                pipe.set(key, 0, ex=window, nx=True)
                pipe.incr(key)
                _, count = await pipe.execute()
            if count > cap:
                raise TooManyRequests(
                    detail="Too many attempts. Please try again later."
                )

    async def succeed(self) -> None:
        if settings.DEBUG:
            return

        await redis_wrapper.redis.delete(self._own)
        if self._shared:
            # Give back this attempt only; other IPs' failures still count.
            left = await redis_wrapper.redis.decr(self._shared)
            if left < 0:
                # It expired meanwhile, and DECR recreated it without an expiry.
                await redis_wrapper.redis.delete(self._shared)
