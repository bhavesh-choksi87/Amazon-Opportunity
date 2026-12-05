"""Sign-in mode discovery and the simple password sign-in."""
import hmac
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import issue_password_token
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/mode")
def auth_mode(settings: Settings = Depends(get_settings)):
    """Public: tells the frontend which sign-in screen to show (none, password or supabase)."""
    return {"mode": settings.auth_mode}


class LoginIn(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginIn, settings: Settings = Depends(get_settings)):
    if settings.auth_mode != "password":
        raise HTTPException(400, "Password sign-in is not switched on")
    if not hmac.compare_digest(body.password.encode(), settings.app_password.encode()):
        time.sleep(1)  # slow down guessing
        raise HTTPException(401, "Wrong password")
    token, exp = issue_password_token(settings)
    return {"access_token": token, "token_type": "bearer", "expires_at": exp}
