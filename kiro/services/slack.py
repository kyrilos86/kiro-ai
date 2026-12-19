import hashlib
import hmac
import logging
import re
import time

import httpx

from ..config import settings

log = logging.getLogger("kiro.slack")
_transport: httpx.AsyncBaseTransport | None = None  # test hook


def verify_signature(raw: bytes, timestamp: str, signature: str, secret: str, now: float | None = None) -> bool:
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs((now or time.time()) - ts) > 60 * 5:
        return False
    base = b"v0:" + timestamp.encode() + b":" + raw
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


_MENTION = re.compile(r"<@[A-Z0-9]+(\|[^>]*)?>")


def strip_mentions(text: str) -> str:
    return _MENTION.sub("", text or "").strip()


async def post_message(channel: str, text: str, thread_ts: str | None = None) -> bool:
    """chat.postMessage. Slack returns HTTP 200 with {"ok": false} on errors, so check the body."""
    payload = {"channel": channel, "text": text[:3500]}
    if thread_ts:
        payload["thread_ts"] = thread_ts
    try:
        async with httpx.AsyncClient(timeout=15, transport=_transport) as client:
            r = await client.post(
                f"{settings.slack_api_url}/chat.postMessage",
                headers={"Authorization": f"Bearer {settings.slack_bot_token}"},
                json=payload,
            )
        body = r.json()
    except Exception as e:
        log.error("Slack post failed: %s", e)
        return False
    if not body.get("ok"):
        log.error("Slack API error: %s", body.get("error"))
        return False
    return True
