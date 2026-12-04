from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# truncate_error=False évite le ValueError de passlib/bcrypt
# quand le mot de passe approche les 72 bytes
pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
    bcrypt__truncate_error=False,
)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def guest_qr_url(pass_id: int, expires_at: datetime) -> str:
    """Lien de l'image QR d'un pass invité (open mat, cours d'essai), valable
    jusqu'à l'expiration du pass — à mettre dans l'email, aucun compte requis."""
    token = create_access_token(
        {"scope": "guest_pass", "pass": pass_id},
        expires_delta=expires_at - datetime.now(timezone.utc),
    )
    return f"{settings.PUBLIC_API_URL.rstrip('/')}/access/guest-qr/{token}"


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None