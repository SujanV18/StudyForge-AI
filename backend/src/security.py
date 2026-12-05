"""Teacher session and private service authentication helpers."""

import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Header, HTTPException, Request

from config import get_settings

settings = get_settings()
_password_hasher = PasswordHasher()


def csrf_token_for(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def require_csrf(request: Request, x_csrf_token: str | None = Header(default=None)) -> None:
    expected = request.session.get("csrf_token", "")
    if not expected or not x_csrf_token or not hmac.compare_digest(expected, x_csrf_token):
        raise HTTPException(status_code=403, detail="A valid CSRF token is required.")


def require_teacher(request: Request) -> str:
    teacher = request.session.get("teacher_username")
    if not teacher or not settings.teacher_username or teacher != settings.teacher_username:
        raise HTTPException(status_code=401, detail="Teacher login is required.")
    return teacher


def verify_teacher_password(username: str, password: str) -> bool:
    if not settings.teacher_username or not settings.teacher_password_hash:
        raise HTTPException(status_code=503, detail="Teacher authentication is not configured.")
    if not hmac.compare_digest(username, settings.teacher_username):
        return False
    try:
        return _password_hasher.verify(settings.teacher_password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def require_service_token(authorization: str | None = Header(default=None)) -> None:
    expected = settings.studyforge_service_token
    if not expected:
        raise HTTPException(status_code=503, detail="Service authentication is not configured.")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(expected, supplied):
        raise HTTPException(status_code=401, detail="Invalid service credentials.")
