"""Authentication helpers: scrypt password hashing and signed HttpOnly session cookies."""

import base64
import hashlib
import hmac
import os
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE_NAME = "todo_session"
SESSION_MAX_AGE_SECONDS = 86400
SESSION_SALT = "lab3-todo-session"

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16


def hash_password(password: str) -> str:
    """Hash a plaintext password with stdlib hashlib.scrypt and a random per-user salt."""
    salt = os.urandom(SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    try:
        algorithm, n_str, r_str, p_str, salt_b64, dk_b64 = stored_hash.split("$")
        if algorithm != "scrypt":
            return False
        n_val = int(n_str)
        r_val = int(r_str)
        p_val = int(p_str)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False

    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
    except ValueError:
        return False

    return hmac.compare_digest(derived, expected)


def _get_serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key=secret, salt=SESSION_SALT)


def create_session_token(username: str, secret: str) -> str:
    """Create a signed, timestamped session token for the given username."""
    serializer = _get_serializer(secret)
    return serializer.dumps({"u": username})


def verify_session_token(
    token: str,
    secret: str,
    max_age_seconds: int = SESSION_MAX_AGE_SECONDS,
) -> str | None:
    """Validate a signed session token and return the username, or None if invalid/expired."""
    if not token:
        return None
    serializer = _get_serializer(secret)
    try:
        payload = serializer.loads(token, max_age=max_age_seconds)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict):
        return None
    username = payload.get("u")
    if not isinstance(username, str) or not username:
        return None
    return username


def is_secure_request(request: Request) -> bool:
    """Detect HTTPS directly or via reverse-proxy headers (Azure App Service)."""
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if forwarded_proto:
        first_proto = forwarded_proto.split(",")[0].strip().lower()
        if first_proto == "https":
            return True
    return request.url.scheme == "https"


def set_session_cookie(
    response: Response,
    request: Request,
    username: str,
    secret: str,
) -> None:
    """Attach the signed HttpOnly session cookie to the HTTP response."""
    token = create_session_token(username=username, secret=secret)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
        path="/",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    """Clear the session cookie on logout."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
        path="/",
    )


def get_current_user(request: Request) -> str:
    """FastAPI dependency returning the authenticated username or raising HTTP 401."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    username = verify_session_token(
        token=token or "",
        secret=request.app.state.session_secret,
    )
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return username


CurrentUserDep = Annotated[str, Depends(get_current_user)]
