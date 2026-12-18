from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.database.supabase_client import SupabaseAuthGateway


@pytest.mark.parametrize("path", ["/login", "/reset-password"])
def test_recovery_redirect_and_flow(path):
    origin = "https://app.example.com"
    settings = Settings(CORS_ORIGINS=[origin])
    with patch("app.database.supabase_client.create_client") as factory, patch(
        "app.database.supabase_client._require_supabase_configured"
    ), patch("app.database.supabase_client._cached_admin_client"):
        gateway = SupabaseAuthGateway(settings)
        gateway.send_password_recovery("Test@example.com", origin + path)
        assert factory.call_args.kwargs["options"].flow_type == "implicit"
        factory.return_value.auth.reset_password_for_email.assert_called_once_with(
            "test@example.com", options={"redirect_to": origin + "/reset-password"}
        )
        with pytest.raises(HTTPException) as exc:
            gateway.send_password_recovery("test@example.com", origin + ".evil.example/reset-password")
        assert exc.value.status_code == 400
