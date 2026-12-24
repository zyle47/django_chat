import hashlib

from django.core.cache import caches


def is_rate_limited(key: str, limit: int, window: int) -> bool:
    """Increment hit counter for key. Return True if limit exceeded within window seconds.

    Counters live in their own cache: the default one holds only 300 entries, so
    an attacker could push a counter out by filling it with other keys. Keys are
    hashed because they contain user input of any length.
    """
    cache = caches["ratelimit"]
    key = hashlib.sha256(key.encode()).hexdigest()
    if cache.add(key, 1, window):
        return False
    if cache.get(key, 0) >= limit:
        return True
    try:
        cache.incr(key)
    except ValueError:  # expired between the two calls
        cache.set(key, 1, window)
    return False
