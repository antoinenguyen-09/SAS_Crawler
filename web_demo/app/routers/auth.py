"""Authentication + user profile endpoints (17 APIs)."""
import random
import uuid
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel

from .. import store
from ..core import (DEMO_2FA_CODE, REFRESH_TTL, TOKEN_TTL, decode_token,
                    hash_password, make_token, now_iso, verify_password)
from ..deps import get_current_user, get_or_404
from ..meta import api_meta

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _tokens_for(user: dict) -> dict:
    access = make_token({"sub": user["id"], "role": user["role"]}, TOKEN_TTL, "access")
    refresh = make_token({"sub": user["id"]}, REFRESH_TTL, "refresh")
    sid = store.create_session(user["id"], "web")
    store.audit(user, "login", user["email"])
    store.notify(user["id"], "Đăng nhập thành công", "Phiên đăng nhập mới từ 127.0.0.1")
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer",
            "expires_in": TOKEN_TTL, "session_id": sid,
            "user": store.public_user(user)}


class LoginBody(BaseModel):
    email: str
    password: str


class TwoFABody(BaseModel):
    challenge_id: str
    code: str


class RefreshBody(BaseModel):
    refresh_token: str


class ForgotBody(BaseModel):
    email: str


class ResetBody(BaseModel):
    reset_token: str
    new_password: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


class ProfileBody(BaseModel):
    name: str = None
    phone: str = None
    department: str = None


@router.post("/register")
@api_meta(roles="public", flow="auth")
def register(payload: LoginBody):
    if not store.SETTINGS.get("allow_registration", True):
        raise HTTPException(403, "Registration disabled")
    email = payload.email.strip().lower()
    if any(u["email"] == email for u in store.USERS.values()):
        raise HTTPException(409, "Email already registered")
    uid = store.new_id("usr")
    user = {"id": uid, "email": email, "name": email.split("@")[0].title(),
            "role": "guest", "department": "-", "phone": "",
            "password": hash_password(payload.password), "twofa": False,
            "status": "active", "created_at": now_iso(), "last_login": None}
    store.USERS[uid] = user
    store.audit(user, "register", email)
    return _tokens_for(user)


@router.post("/login")
@api_meta(roles="public", flow="auth")
def login(payload: LoginBody):
    email = payload.email.strip().lower()
    user = next((u for u in store.USERS.values() if u["email"] == email), None)
    if not user or not verify_password(payload.password, user["password"]):
        raise HTTPException(401, "Invalid email or password")
    if user["status"] != "active":
        raise HTTPException(403, "Account is disabled")
    user["last_login"] = now_iso()
    if user.get("twofa"):
        cid = uuid.uuid4().hex[:12]
        code = DEMO_2FA_CODE
        store.CHALLENGES[cid] = {"user_id": user["id"], "code": code, "expires": now_iso()}
        return {"requires_2fa": True, "challenge_id": cid,
                "hint": "demo OTP is %s" % code}
    return _tokens_for(user)


@router.post("/verify-2fa")
@api_meta(roles="public", flow="auth-2fa")
def verify_2fa(payload: TwoFABody):
    ch = store.CHALLENGES.get(payload.challenge_id)
    if not ch:
        raise HTTPException(404, "Challenge not found or expired")
    if payload.code != ch["code"]:
        raise HTTPException(401, "Invalid OTP code")
    del store.CHALLENGES[payload.challenge_id]
    user = store.USERS.get(ch["user_id"])
    if not user:
        raise HTTPException(401, "Unknown user")
    return _tokens_for(user)


@router.post("/refresh")
@api_meta(roles="public", flow="auth")
def refresh(payload: RefreshBody):
    payload_decoded = decode_token(payload.refresh_token)
    if not payload_decoded or payload_decoded.get("kind") != "refresh":
        raise HTTPException(401, "Invalid refresh token")
    user = store.USERS.get(payload_decoded.get("sub", ""))
    if not user or user["status"] != "active":
        raise HTTPException(401, "Unknown or disabled user")
    access = make_token({"sub": user["id"], "role": user["role"]}, TOKEN_TTL, "access")
    return {"access_token": access, "token_type": "bearer", "expires_in": TOKEN_TTL}


@router.post("/logout")
@api_meta(roles="any", flow="auth")
def logout(user: dict = Depends(get_current_user), payload: dict = Body(default={})):
    sid = payload.get("session_id")
    if sid:
        store.revoke_session(user["id"], sid)
    store.audit(user, "logout", user["email"])
    return {"ok": True}


@router.post("/logout-everywhere", include_in_schema=False)
@api_meta(roles="any", flow="auth", ui=False)
def logout_everywhere(user: dict = Depends(get_current_user)):
    count = len(store.SESSIONS.get(user["id"], []))
    store.SESSIONS[user["id"]] = []
    store.audit(user, "logout-everywhere", user["email"], "%d sessions revoked" % count)
    return {"ok": True, "revoked": count}


@router.get("/me")
@api_meta(roles="any", flow="auth")
def me(user: dict = Depends(get_current_user)):
    return store.public_user(user)


@router.post("/forgot-password")
@api_meta(roles="public", flow="auth")
def forgot_password(payload: ForgotBody):
    email = payload.email.strip().lower()
    user = next((u for u in store.USERS.values() if u["email"] == email), None)
    # always answer ok to avoid user enumeration
    if user:
        token = uuid.uuid4().hex
        store.RESET_TOKENS[token] = {"user_id": user["id"], "expires": now_iso()}
        # demo only: real systems email this token instead of returning it
        return {"ok": True, "message": "Reset instructions sent", "reset_token": token}
    return {"ok": True, "message": "Reset instructions sent"}


@router.post("/reset-password")
@api_meta(roles="public", flow="auth")
def reset_password(payload: ResetBody):
    entry = store.RESET_TOKENS.get(payload.reset_token)
    if not entry:
        raise HTTPException(400, "Invalid or expired reset token")
    user = store.USERS.get(entry["user_id"])
    if not user:
        raise HTTPException(404, "User not found")
    user["password"] = hash_password(payload.new_password)
    del store.RESET_TOKENS[payload.reset_token]
    store.audit(user, "reset-password", user["email"])
    return {"ok": True}


@router.delete("/sessions/{sid}")
@api_meta(roles="any", flow="auth")
def revoke_session(sid: str, user: dict = Depends(get_current_user)):
    if not store.revoke_session(user["id"], sid):
        raise HTTPException(404, "Session not found")
    return {"ok": True}


# ------------------------------------------------------------------ profile
@router.get("/profile")
@api_meta(roles="any", flow="profile")
def get_profile(user: dict = Depends(get_current_user)):
    return store.public_user(user)


@router.put("/profile")
@api_meta(roles="any", flow="profile")
def update_profile(payload: ProfileBody, user: dict = Depends(get_current_user)):
    for k in ("name", "phone", "department"):
        if getattr(payload, k, None) is not None:
            user[k] = getattr(payload, k)
    store.audit(user, "profile-update", user["id"])
    return store.public_user(user)


@router.post("/profile/change-password")
@api_meta(roles="any", flow="profile")
def change_password(payload: PasswordBody, user: dict = Depends(get_current_user)):
    if not verify_password(payload.current_password, user["password"]):
        raise HTTPException(400, "Current password is incorrect")
    if len(payload.new_password) < 6:
        raise HTTPException(422, "New password must be at least 6 characters")
    user["password"] = hash_password(payload.new_password)
    store.audit(user, "change-password", user["id"])
    return {"ok": True}


@router.get("/profile/sessions")
@api_meta(roles="any", flow="profile")
def profile_sessions(user: dict = Depends(get_current_user)):
    return {"items": store.SESSIONS.get(user["id"], []),
            "current": store.SESSIONS.get(user["id"], [{}])[-1].get("id")}


@router.delete("/profile/sessions/{sid}")
@api_meta(roles="any", flow="profile")
def revoke_profile_session(sid: str, user: dict = Depends(get_current_user)):
    if not store.revoke_session(user["id"], sid):
        raise HTTPException(404, "Session not found")
    return {"ok": True}


@router.post("/profile/2fa/enable")
@api_meta(roles="any", flow="profile-2fa")
def enable_2fa(user: dict = Depends(get_current_user)):
    user["twofa"] = True
    store.audit(user, "2fa-enable", user["id"])
    return {"ok": True, "twofa": True, "demo_code": DEMO_2FA_CODE}


@router.post("/profile/2fa/disable")
@api_meta(roles="any", flow="profile-2fa")
def disable_2fa(user: dict = Depends(get_current_user)):
    user["twofa"] = False
    store.audit(user, "2fa-disable", user["id"])
    return {"ok": True, "twofa": False}
