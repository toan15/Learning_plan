from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

BASE_DIR = Path(__file__).resolve().parent.parent

VALID_TEACHING_STYLES = {"basic", "academic", "exam_prep"}
VALID_LANGUAGES = {"vi", "en"}


class Settings(BaseSettings):
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    AUTH_MODE: str = "local"
    DATABASE_URL: str = "sqlite:///./data/study.db"
    STORAGE_DIR: str = "./data/uploads"
    DEFAULT_TEACHING_STYLE: str = "academic"
    DEFAULT_LANGUAGE: str = "vi"
    MAX_OCR_PAGES: int = 30
    MAX_UPLOAD_SIZE_MB: int = 50
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> str:
        url = self.DATABASE_URL.strip()
        if url.startswith("sqlite:///./"):
            rel_path = url.removeprefix("sqlite:///./")
            db_path = (BASE_DIR / rel_path).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            # Relative path like sqlite:///data/study.db
            rel_path = url.removeprefix("sqlite:///")
            # Check if it's already a Windows drive path like C:/...
            if len(rel_path) > 1 and rel_path[1] == ":":
                db_path = Path(rel_path)
            else:
                db_path = (BASE_DIR / rel_path).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        return url

    @property
    def resolved_storage_dir(self) -> Path:
        raw = Path(self.STORAGE_DIR)
        path = raw if raw.is_absolute() else (BASE_DIR / raw).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


def mask_api_key(api_key: str) -> str:
    key = (api_key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def get_setting_value(db: Session, key: str, default: str = "") -> str:
    from app.models import AppSetting

    row = db.get(AppSetting, key)
    if row is not None and row.value is not None:
        return row.value
    return default


def set_setting_value(db: Session, key: str, value: str) -> None:
    from datetime import datetime, timezone
    from app.models import AppSetting

    row = db.get(AppSetting, key)
    now = datetime.now(timezone.utc)
    if row is None:
        row = AppSetting(key=key, value=value, updated_at=now)
        db.add(row)
    else:
        row.value = value
        row.updated_at = now


def get_gemini_api_key(db: Session) -> str:
    db_key = get_setting_value(db, "gemini_api_key", "").strip()
    if db_key:
        return db_key
    return get_settings().GEMINI_API_KEY.strip()


def get_runtime_settings(db: Session) -> dict:
    settings = get_settings()
    api_key = get_gemini_api_key(db)
    model = get_setting_value(db, "gemini_model", "").strip() or settings.GEMINI_MODEL
    style = get_setting_value(db, "default_teaching_style", "").strip() or settings.DEFAULT_TEACHING_STYLE
    if style not in VALID_TEACHING_STYLES:
        style = "academic"
    language = get_setting_value(db, "default_language", "").strip() or settings.DEFAULT_LANGUAGE
    if language not in VALID_LANGUAGES:
        language = "vi"
    return {
        "has_api_key": bool(api_key),
        "api_key_masked": mask_api_key(api_key),
        "gemini_model": model,
        "default_teaching_style": style,
        "default_language": language,
        "auth_mode": settings.AUTH_MODE,
        "max_ocr_pages": settings.MAX_OCR_PAGES,
    }
