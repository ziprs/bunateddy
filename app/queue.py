import os

from redis import Redis
from rq import Queue

redis_conn = Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
# 30 menit: default RQ (180 s) bisa membunuh job PDF besar di tengah embedding
ingest_queue = Queue("ingest", connection=redis_conn, default_timeout=1800)
