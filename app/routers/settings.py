from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import get_gemini_api_key, get_runtime_settings, set_setting_value
from app.database import get_db
from app.models import User
from app.schemas import SettingsOut, SettingsUpdateRequest, TestGeminiRequest, TestGeminiResponse
from app.services.gemini_client import GeminiAPIError, GeminiClient

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_app_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
):
    return SettingsOut(**get_runtime_settings(db))


@router.put("", response_model=SettingsOut)
def update_app_settings(
    payload: SettingsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
):
    if payload.gemini_api_key is not None:
        set_setting_value(db, "gemini_api_key", payload.gemini_api_key.strip())
    if payload.gemini_model is not None and payload.gemini_model.strip():
        set_setting_value(db, "gemini_model", payload.gemini_model.strip())
    if payload.default_teaching_style is not None:
        set_setting_value(db, "default_teaching_style", payload.default_teaching_style)
    if payload.default_language is not None:
        set_setting_value(db, "default_language", payload.default_language)
    db.commit()
    return SettingsOut(**get_runtime_settings(db))


@router.post("/test-gemini", response_model=TestGeminiResponse)
def test_gemini_connection(
    payload: TestGeminiRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
):
    runtime = get_runtime_settings(db)
    req = payload or TestGeminiRequest()
    api_key = (req.gemini_api_key or "").strip() or get_gemini_api_key(db)
    model = (req.gemini_model or "").strip() or runtime["gemini_model"]

    try:
        client = GeminiClient(api_key=api_key, model=model)
        result = client.test_connection()
        return TestGeminiResponse(**result)
    except GeminiAPIError as exc:
        return TestGeminiResponse(ok=False, model=model, message=str(exc))
