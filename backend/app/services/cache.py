import logging

from app.config import REDIS_URL

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(REDIS_URL)


def ping() -> bool | None:
    """Return None when Redis is not configured, else whether PING succeeded.

    Redis is provisioned for future caching; sessions, messages, reports and
    uploaded assets stay in PostgreSQL and on disk.
    """
    if not REDIS_URL:
        return None
    from redis import Redis

    client = Redis.from_url(
        REDIS_URL, socket_connect_timeout=1.5, socket_timeout=1.5
    )
    try:
        return bool(client.ping())
    except Exception:
        logger.warning("Redis ping failed")
        return False
