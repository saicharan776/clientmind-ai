"""Leased delivery. Credentials and message bodies must never enter logs."""
import asyncio
import logging
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from app.services.hindsight_service import HindsightCloudGateway

log = logging.getLogger(__name__)


async def deliver(settings, topic, job):
    if topic == "message_email":
        origin = settings.INVITE_ORIGIN.rstrip("/")
        if urlsplit(origin).scheme != "https" and not (settings.APP_ENV == "staging" and origin == "http://127.0.0.1:3107"):
            raise ValueError("HTTPS origin required")
        if settings.APP_ENV != "production" and job["email"].lower() not in {
            s.strip().lower() for s in settings.QA_EMAIL_ALLOWLIST.split(",") if s.strip()
        }:
            raise ValueError("Recipient outside QA allowlist")
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post("https://api.brevo.com/v3/smtp/email",
                headers={"api-key": settings.BREVO_API_KEY},
                json={"sender": {"name": "ClientMind AI", "email": settings.INVITE_SENDER},
                      "to": [{"email": job["email"]}],
                      "headers": {"idempotencyKey": job["key"]},
                      "subject": "ClientMind project inbox update",
                      "textContent": f"You have new project activity. Sign in to view it at {origin}/inbox"})
            response.raise_for_status()
            return response.json()["messageId"]
    if topic != "project_memory":
        raise ValueError("Unsupported topic")
    ref = "interaction-" + job["interaction"]
    result = await HindsightCloudGateway(settings).retain(
        bank_id=job["bank"], content=job["content"], document_id=ref,
        timestamp=datetime.fromisoformat(job["occurred"]),
        tags=["client:" + job["client"], "project:" + job["project"], "audience:" + job["audience"]],
        metadata={"interaction_id": job["interaction"], "project_id": job["project"]})
    if not getattr(result, "success", False):
        raise ValueError("Unconfirmed provider response")
    return ref


async def dispatch_one(db, settings, topic):
    async def rpc(name, **params):
        return (await asyncio.to_thread(db.rpc(name, params).execute)).data
    job = await rpc("claim_delivery", p_topic=topic)
    if not job or job.get("skipped"):
        return bool(job)
    ref = None
    try:
        ref = await asyncio.wait_for(deliver(settings, topic, job), timeout=45)
    except Exception as exc:
        log.warning("Delivery deferred %s %s", topic, type(exc).__name__)
    confirmed = await rpc("finish_delivery", p_id=job["id"], p_lease=job["lease"], p_ref=ref)
    if not confirmed:
        log.warning("Stale delivery lease %s", topic)
    return True


async def run_workers(settings):
    from supabase import create_client
    db = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
    topics = []
    if settings.BREVO_API_KEY and settings.INVITE_SENDER:
        topics.append("message_email")
    if settings.hindsight_configured:
        topics.append("project_memory")
    if not topics:
        raise RuntimeError("No delivery provider configured")
    while True:
        active = False
        for topic in topics:
            try:
                active |= await dispatch_one(db, settings, topic)
            except Exception as exc:
                log.warning("Queue unavailable %s %s", topic, type(exc).__name__)
        await asyncio.sleep(1 if active else 15)


if __name__ == "__main__":
    from app.core.config import get_settings
    asyncio.run(run_workers(get_settings()))

