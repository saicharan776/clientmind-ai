from datetime import datetime, timezone
from html import escape

import httpx
from fastapi import HTTPException
from supabase_auth.errors import AuthApiError

from app.core.config import Settings
from app.core.security import hash_token
from app.database.supabase_client import _cached_admin_client


def send_invitation(settings: Settings, email: str, business: str, role: str, token: str):
    link = f"{settings.INVITE_ORIGIN}/join#{token}"
    name = escape(" ".join(business.split()))
    label = "an employee" if role == "employee" else "a client portal user"
    response = httpx.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": settings.BREVO_API_KEY},
        json={
            "sender": {"name": "ClientMind AI", "email": settings.INVITE_SENDER},
            "to": [{"email": email}],
            "subject": "You’re invited to a ClientMind AI workspace",
            "htmlContent": (
                "<h2>Join your team on ClientMind AI</h2>"
                f"<p>You’re invited to <strong>{name}</strong> as {label}.</p>"
                f'<p><a href="{link}">Accept invitation</a></p>'
                "<p>Create your password or sign in with your existing account. "
                "This private link expires in seven days. Do not forward it. "
                "If you weren't expecting this invitation, ignore this email.</p>"
            ),
        },
        timeout=15,
    )
    response.raise_for_status()


def pending_email_invite(settings: Settings, token: str):
    # Legacy owner-visible tokens must never authorize email confirmation.
    if token.startswith("mail."):
        db = _cached_admin_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
        rows = (db.table("business_invitations").select("email,role,business_id")
                .eq("token_hash", hash_token(token)).eq("status", "pending")
                .gt("expires_at", datetime.now(timezone.utc).isoformat()).limit(1).execute().data)
        if rows:
            row = rows[0]
            business = db.table("businesses").select("name").eq("id", row["business_id"]).single().execute()
            return {"email": row["email"], "role": row["role"], "workspace": business.data["name"]}
    raise HTTPException(410, "This invitation is invalid, expired, revoked or already accepted.")


def create_invited_account(settings: Settings, token: str, password: str, name: str):
    invite = pending_email_invite(settings, token)
    db = _cached_admin_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
    try:
        # Only create. Never replace an existing user's credentials.
        db.auth.admin.create_user({
            "email": invite["email"], "email_confirm": True, "password": password,
            "user_metadata": {"full_name": name},
        })
    except AuthApiError as exc:
        if exc.code in {"email_exists", "user_already_exists"}:
            raise HTTPException(409, "Account already exists. Sign in with your existing password.") from None
        raise HTTPException(400, "Account creation failed. Check your password or sign in if registered.") from None
    return {"email": invite["email"]}
