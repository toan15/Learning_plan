from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User

LOCAL_USER_ID = "local-user"


def ensure_local_user(db: Session) -> User:
    user = db.get(User, LOCAL_USER_ID)
    if user is not None:
        return user

    user = User(
        id=LOCAL_USER_ID,
        email="local@docututor.local",
        display_name="Học viên cá nhân",
        role="owner",
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        existing = db.get(User, LOCAL_USER_ID)
        if existing is not None:
            return existing
        raise


def get_current_user(db: Session = Depends(get_db)) -> User:
    """Resolve active user; designed to swap cleanly from local mode to JWT/OAuth."""
    settings = get_settings()
    if settings.AUTH_MODE == "local":
        return ensure_local_user(db)

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=(
            f"AUTH_MODE='{settings.AUTH_MODE}' chưa được kích hoạt. "
            "Hãy triển khai xác thực JWT/OAuth trong app/auth.py."
        ),
    )
