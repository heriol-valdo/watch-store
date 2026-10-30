"""Limitation des tentatives de connexion, partagée par toutes les instances du service (Redis)."""


class LoginRateLimiter:
    def __init__(self, redis, max_attempts: int, window_seconds: int):
        self.redis, self.max, self.window = redis, max_attempts, window_seconds

    async def allow(self, key: str) -> bool:
        k = f"login-attempts:{key}"
        n = await self.redis.incr(k)
        if n == 1:
            await self.redis.expire(k, self.window)
        return n <= self.max
