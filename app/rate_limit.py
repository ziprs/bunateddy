import os
import time

from fastapi import HTTPException, Request

from app.auth import get_current_user
from app.cache import redis_client

RATE_LIMIT_MAX = int(os.environ.get("RATE_LIMIT_MAX", "20"))
RATE_LIMIT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW", "60"))


def check_rate_limit(request: Request, bucket: str, max_requests: int | None = None) -> None:
    limit = max_requests if max_requests is not None else RATE_LIMIT_MAX
    # Kuota per user login, bukan per IP: di Docker Desktop semua browser di PC ini terlihat
    # sebagai satu IP gateway (172.18.0.1), jadi per-IP membuat semua user berbagi satu kuota.
    user = get_current_user(request)
    if user:
        identity = f"user:{user['user_id']}"
    else:
        identity = f"ip:{request.client.host if request.client else 'unknown'}"
    window = int(time.time()) // RATE_LIMIT_WINDOW
    key = f"teddy:ratelimit:{bucket}:{identity}:{window}"

    try:
        count = redis_client.incr(key)
        if count == 1:
            # Hanya di request pertama; kalau tiap request, jendelanya tidak pernah berakhir
            redis_client.expire(key, RATE_LIMIT_WINDOW)
    except Exception:
        return  # Redis mati -> fail-open (keputusan sadar: lindungi kapasitas, bukan data)

    if count > limit:
        raise HTTPException(
            status_code=429,
            detail=f"Terlalu banyak request. Coba lagi dalam {RATE_LIMIT_WINDOW} detik.",
        )
