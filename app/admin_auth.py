"""Who may use the /admin routes: an active Sarthi team admin signed in with Google (`Authorization: Bearer`), or,
as a break-glass fallback, the platform's ADMIN_API_KEY sent as the X-Admin-Key header."""
import hmac
import os

from fastapi import Header, HTTPException


def require_admin(x_admin_key: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> None:
    if authorization and authorization.lower().startswith("bearer "):
        from app import team
        from app.owner_api import current_user

        member = team.member_for(current_user(authorization))
        if member and member["active"] and member["role"] == "admin":
            return
        raise HTTPException(status_code=403, detail="Only Sarthi HQ admins can open this page")
    expected = os.environ.get("ADMIN_API_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="Set ADMIN_API_KEY on the API to use this view")
    if not x_admin_key or not hmac.compare_digest(x_admin_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Wrong admin key")
