import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ApiToken, User

# Token must outlive the judging period (live link stays up until 31 January).
TOKEN_DAYS = 60


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(session: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)  # random and impossible to guess
    expires = datetime.now(timezone.utc) + timedelta(days=TOKEN_DAYS)
    session.add(ApiToken(token_hash=hash_token(token), user_id=user.id, expires_at=expires))
    return token


def user_for_token(session: Session, token: str) -> User | None:
    row = session.get(ApiToken, hash_token(token))
    if row is None or row.expires_at < datetime.now(timezone.utc):
        return None
    return session.get(User, row.user_id)
