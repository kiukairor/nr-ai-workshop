"""Plain-words checks of the New Relic side, shared by the page status and preflight.py.

Nothing here is needed for the instrumentation itself; it only answers "why is nothing
arriving in New Relic?" without anyone having to read container logs.
"""

import asyncio
import os
import re
import ssl


def license_key() -> str:
    return (os.getenv("NEW_RELIC_LICENSE_KEY") or "").strip()


def key_problem(key: str | None = None) -> str | None:
    """Return what looks wrong with the key, or None if its shape is right."""
    key = license_key() if key is None else key
    if not key:
        return "No licence key. Paste it after NEW_RELIC_LICENSE_KEY= in the .env file."
    if key.startswith("NRAK-"):
        return "That is a user key (NRAK-...). You need the INGEST - LICENSE key, which ends in NRAL."
    if key[:1] in "\"'" or key[-1:] in "\"'":
        return "The licence key has quotes around it. Remove them in the .env file."
    if len(key) != 40 or not key.endswith("NRAL"):
        return f"The licence key should be 40 characters ending in NRAL; this one is {len(key)} characters. Copy it again."
    return None


def region(key: str | None = None) -> str:
    """'EU' or 'US', read from the key the same way the New Relic agent does."""
    key = license_key() if key is None else key
    return "EU" if re.match(r"^eu\d\dx", key) else "US"


def collector_host(key: str | None = None) -> str:
    key = license_key() if key is None else key
    m = re.match(r"^([a-z]{2,3}\d{2})x", key)
    return f"collector.{m.group(1)}.nr-data.net" if m else "collector.newrelic.com"


async def reachable(host: str, timeout: float = 5.0) -> bool:
    """Can this container open a TLS connection to the host on port 443?"""
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, 443, ssl=ssl.create_default_context()), timeout)
        writer.close()
        return True
    except Exception:
        return False
