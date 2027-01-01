"""Baseline API security headers and process-local rate limiting.

For multi-instance production deployments, replace the in-memory limiter with
a shared store such as Redis so limits apply across all instances.
"""
import json
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class SecurityMiddleware(BaseHTTPMiddleware):
    WINDOW_SECONDS = 60
    GENERAL_LIMIT = 120
    AUTH_LIMIT = 8

    def __init__(self, app):
        super().__init__(app)
        self.requests = defaultdict(deque)

    async def dispatch(self, request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        path = request.url.path
        is_auth = path in {"/api/auth/login", "/api/auth/register"}
        limit = self.AUTH_LIMIT if is_auth else self.GENERAL_LIMIT
        key = (client_ip, "auth" if is_auth else "general")
        now = time.monotonic()
        bucket = self.requests[key]

        while bucket and now - bucket[0] >= self.WINDOW_SECONDS:
            bucket.popleft()

        if path.startswith("/api/") and len(bucket) >= limit:
            response = JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait and try again."},
                headers={"Retry-After": str(self.WINDOW_SECONDS)},
            )
        else:
            if path.startswith("/api/"):
                bucket.append(now)
            response = await call_next(request)

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else "no-cache"
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
