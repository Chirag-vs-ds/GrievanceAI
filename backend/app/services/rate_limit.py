"""Bounded single-worker sliding windows. Use a trusted edge limiter at scale."""
import threading
import time
from collections import deque

from fastapi import HTTPException, Request


class RateLimit:
    def __init__(self, per_client: int, total: int):
        self.per_client = per_client
        self.total = total
        self.events = deque()
        self.lock = threading.Lock()

    def __call__(self, request: Request):
        client = request.client.host if request.client else "unknown"
        with self.lock:
            now = time.monotonic()
            while self.events and self.events[0][0] <= now - 60:
                self.events.popleft()
            if (len(self.events) >= self.total or
                    sum(host == client for _, host in self.events) >= self.per_client):
                raise HTTPException(429, "Too many requests. Please wait one minute.",
                                    headers={"Retry-After": "60"})
            self.events.append((now, client))


login_limit = RateLimit(10, 60)
tracking_limit = RateLimit(20, 240)
submission_limit = RateLimit(10, 120)
