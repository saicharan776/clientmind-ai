from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.invitation_mail import send_invitation


def test_staging_invitation_blocks_unlisted_address_before_writing():
    from app.api.v1.businesses import email_invitation
    from app.schemas.business import InvitationCreateRequest

    settings = Settings(_env_file=None, APP_ENV="staging", BREVO_API_KEY="test",
                        INVITE_SENDER="test@example.org", QA_EMAIL_ALLOWLIST="qa@example.org")
    repo = MagicMock()
    with pytest.raises(HTTPException) as error:
        email_invitation(InvitationCreateRequest(email="other@example.org", role="employee"),
                         MagicMock(), repo, settings)
    assert error.value.status_code == 403
    repo.create_invitation.assert_not_called()


@pytest.mark.parametrize("role", ["employee", "client"])
def test_repeat_mail_has_distinct_subjects_and_visible_actions(role):
    settings = Settings(_env_file=None, INVITE_SENDER="sender@example.org")
    with patch("app.services.invitation_mail.httpx.post") as post:
        for token in ("mail.first", "mail.second"):
            send_invitation(settings, "qa@example.org", "Team <QA>\r\nStudio", role, token)
    first, second = [call.kwargs["json"] for call in post.call_args_list]
    assert first["subject"] != second["subject"]
    for mail, token in zip((first, second), ("mail.first", "mail.second")):
        assert "\n" not in mail["subject"] and token not in mail["subject"]
        link = settings.INVITE_ORIGIN + "/join#" + token
        assert link in mail["textContent"]
        assert f'href="{link}"' in mail["htmlContent"]
        assert "Accept invitation to Team &lt;QA&gt; Studio" in mail["htmlContent"]
        assert "Accept invitation to Team <QA> Studio" in mail["textContent"]


@pytest.mark.parametrize("status", [429, 503])
def test_provider_rejection_revokes_invitation(status, monkeypatch):
    from app.api.v1.businesses import email_invitation
    from app.schemas.business import InvitationCreateRequest

    ctx, repo = MagicMock(), MagicMock()
    settings = Settings(_env_file=None, BREVO_API_KEY="test", INVITE_SENDER="test@example.org")
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.org"))
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: response)
    with pytest.raises(HTTPException) as failure:
        email_invitation(InvitationCreateRequest(email="qa@example.org", role="employee"),
                         ctx, repo, settings)
    assert failure.value.status_code == 502
    repo.revoke_invitation.assert_called_once_with(
        business_id=ctx.business_id, invitation_id=repo.create_invitation.return_value.id)
