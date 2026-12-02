from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.auth import ensure_local_user, get_current_user
from app.database import Base, get_db
from app.main import app
from app.models import User
from app.schemas import (
    CurriculumOutput,
    IllustrativeExampleOutput,
    KeyTermOutput,
    LessonContentOutput,
    LessonPlan,
    ModulePlan,
    QAAnswerOutput,
    QuickCheckOutput,
    TeachingSectionOutput,
)
from app.services.storage import LocalFileStorage, get_storage_service


class FakeGeminiClient:
    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        self.api_key = api_key
        self.model = model

    def test_connection(self) -> dict:
        return {"ok": True, "model": self.model, "message": "OK"}

    def ocr_image(self, image_bytes: bytes, mime_type: str, context_hint: str = "") -> str:
        return "OCR text"

    def generate_structured(self, system_instruction: str, prompt: str, response_schema, temperature: float = 0.2):
        if response_schema is CurriculumOutput:
            return CurriculumOutput(
                course_title="Khóa học Học Máy Cơ Bản",
                overview="Khóa học giới thiệu hồi quy tuyến tính và hàm mất mát MSE.",
                target_audience="Người mới học ML",
                estimated_minutes=25,
                modules=[
                    ModulePlan(
                        module_title="Nền tảng Hồi quy",
                        lessons=[
                            LessonPlan(
                                lesson_title="Hồi quy tuyến tính và MSE",
                                brief_goal="Hiểu mô hình tuyến tính và công thức MSE.",
                                segment_codes=["S1", "S2"],
                            )
                        ],
                    )
                ],
            )

        if response_schema is LessonContentOutput:
            return LessonContentOutput(
                learning_objectives=["Hiểu phương trình hồi quy tuyến tính", "Nắm công thức MSE"],
                core_summary="Hồi quy tuyến tính dự đoán đầu ra liên tục [S1], tối ưu bằng MSE [S2] [S999].",
                teaching_sections=[
                    TeachingSectionOutput(
                        heading="Mô hình tuyến tính",
                        explanation_markdown="Mô hình có dạng $\\hat{y} = wx + b$ [S1].",
                        illustrative_example=IllustrativeExampleOutput(
                            title="Dự đoán giá nhà",
                            content_markdown="Ví dụ dự đoán giá nhà theo diện tích.",
                            is_from_document=False,
                            citations=[],
                        ),
                        citations=["S1", "S999"],
                    )
                ],
                key_terms_and_formulas=[
                    KeyTermOutput(
                        term="Mean Squared Error (MSE)",
                        definition="Trung bình bình phương sai số dự đoán [S2].",
                        citations=["S2"],
                    )
                ],
                quick_checks=[
                    QuickCheckOutput(
                        question="Hồi quy tuyến tính dùng cho loại đầu ra nào?",
                        options=["Giá trị liên tục", "Phân cụm không nhãn"],
                        correct_answer="Giá trị liên tục",
                        explanation="Được nêu tại đoạn đầu tài liệu [S1].",
                        citations=["S1"],
                    )
                ],
                accuracy_notes="",
            )

        if response_schema is QAAnswerOutput:
            if "nấu phở" in prompt.lower():
                return QAAnswerOutput(
                    answer_markdown="Nội dung này không có trong tài liệu bạn đã tải lên.",
                    citations=[],
                    is_out_of_scope=True,
                )
            return QAAnswerOutput(
                answer_markdown="Hàm mất mát MSE đo trung bình bình phương sai số giữa giá trị thực và dự đoán [S2].",
                citations=["S2", "S999"],
                is_out_of_scope=False,
            )

        raise AssertionError(f"Unexpected schema: {response_schema}")


@pytest.fixture()
def client_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def _pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, expire_on_commit=False
    )
    Base.metadata.create_all(bind=test_engine)

    with TestingSessionLocal() as db:
        ensure_local_user(db)
        db.add(User(id="user-b", email="b@example.com", display_name="User B", role="learner"))
        db.commit()

    storage = LocalFileStorage(base_dir=tmp_path / "uploads")

    def _override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_storage_service] = lambda: storage

    monkeypatch.setattr("app.routers.documents.GeminiClient", FakeGeminiClient)
    monkeypatch.setattr("app.routers.lessons.GeminiClient", FakeGeminiClient)
    monkeypatch.setattr("app.routers.settings.GeminiClient", FakeGeminiClient)

    with TestClient(app) as client:
        yield client, TestingSessionLocal, storage

    app.dependency_overrides.clear()
    test_engine.dispose()


def test_full_learning_flow_and_tenant_isolation(client_ctx) -> None:
    client, TestingSessionLocal, _storage = client_ctx

    # 1. Health check & Settings
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    res = client.put(
        "/api/v1/settings",
        json={"gemini_api_key": "AIza-fake-test-key-123456", "gemini_model": "gemini-2.5-flash"},
    )
    assert res.status_code == 200
    assert res.json()["has_api_key"] is True
    assert res.json()["api_key_masked"] != "AIza-fake-test-key-123456"

    # 2. Upload markdown document
    md_bytes = (
        "# Hồi quy tuyến tính\n\n"
        "Hồi quy tuyến tính là mô hình dự đoán giá trị liên tục theo phương trình y = wx + b.\n\n"
        "## Hàm mất mát MSE\n\n"
        "Mean Squared Error (MSE) tính trung bình bình phương sai số giữa nhãn thật và giá trị dự đoán."
    ).encode("utf-8")

    res = client.post(
        "/api/v1/documents",
        files={"file": ("ml_intro.md", md_bytes, "text/markdown")},
    )
    assert res.status_code == 202
    doc_id = res.json()["id"]

    # BackgroundTasks runs before TestClient returns; document should be ready
    res = client.get(f"/api/v1/documents/{doc_id}")
    assert res.status_code == 200
    assert res.json()["status"] == "ready"
    assert res.json()["total_segments"] >= 2

    # 3. Fetch segments & course
    segs = client.get(f"/api/v1/documents/{doc_id}/segments").json()
    assert segs[0]["segment_code"] == "S1"

    course = client.get(f"/api/v1/documents/{doc_id}/course").json()
    assert course["title"] == "Khóa học Học Máy Cơ Bản"
    lesson_id = course["modules"][0]["lessons"][0]["id"]

    # 4. Generate lesson & verify hallucinated citation S999 is scrubbed
    lesson = client.post(f"/api/v1/lessons/{lesson_id}/generate", json={"teaching_style": "basic"}).json()
    assert lesson["status"] == "ready"
    assert "S999" not in lesson["content"]["core_summary"]
    sec_cites = [c["segment_code"] for c in lesson["content"]["teaching_sections"][0]["citations"]]
    assert sec_cites == ["S1"]
    assert lesson["content"]["teaching_sections"][0]["illustrative_example"]["is_from_document"] is False

    # 5. Mark completed -> course progress becomes 100%
    prog = client.patch(f"/api/v1/lessons/{lesson_id}/progress", json={"is_completed": True}).json()
    assert prog["is_completed"] is True
    course_after = client.get(f"/api/v1/documents/{doc_id}/course").json()
    assert course_after["progress_percent"] == 100

    # 6. Inline Q&A (in-scope and out-of-scope)
    qa_in = client.post(f"/api/v1/lessons/{lesson_id}/qa", json={"question": "MSE là gì?"}).json()
    assert len(qa_in) == 2
    assert qa_in[1]["is_out_of_scope"] is False
    assert [c["segment_code"] for c in qa_in[1]["citations"]] == ["S2"]

    qa_out = client.post(f"/api/v1/lessons/{lesson_id}/qa", json={"question": "Cách nấu phở bò?"}).json()
    assert qa_out[1]["is_out_of_scope"] is True

    # 7. Multi-user tenant isolation check: switch current user to user-b
    def _as_user_b():
        with TestingSessionLocal() as db:
            return db.get(User, "user-b")

    app.dependency_overrides[get_current_user] = _as_user_b
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/course").status_code == 404
    assert client.get(f"/api/v1/lessons/{lesson_id}").status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 404

    # 8. Restore owner and delete document cleanly
    app.dependency_overrides.pop(get_current_user, None)
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
