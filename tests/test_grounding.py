from __future__ import annotations

from dataclasses import dataclass

from app.schemas import CurriculumOutput, LessonPlan, ModulePlan
from app.services.curriculum import validate_and_repair_curriculum
from app.services.tutor import scrub_inline_citations, verify_citations


@dataclass
class FakeSegment:
    segment_code: str
    order_index: int
    location_label: str
    heading: str
    content: str
    is_ocr: bool = False


def test_verify_citations_filters_invalid_and_enriches() -> None:
    seg_map = {
        "S1": FakeSegment("S1", 1, "Trang 1", "Khái niệm", "Entropy đo độ bất định của nguồn tin.", False),
        "S2": FakeSegment("S2", 2, "Trang 2", "Công thức", "H(X) = -sum p(x) log2 p(x).", True),
    }

    verified = verify_citations(["s1", "[S2]", "S1", "S999", "invalid"], seg_map)
    assert len(verified) == 2
    assert verified[0]["segment_code"] == "S1"
    assert verified[0]["location_label"] == "Trang 1"
    assert "Entropy" in verified[0]["excerpt"]
    assert verified[1]["segment_code"] == "S2"
    assert verified[1]["is_ocr"] is True


def test_scrub_inline_citations_removes_hallucinated_codes() -> None:
    valid = {"S1", "S2"}
    raw = "Khái niệm này được định nghĩa ở [S1] và mở rộng tại [s2, S999]. Chi tiết ảo [S404]."
    cleaned = scrub_inline_citations(raw, valid)
    assert "[S1]" in cleaned
    assert "[S2]" in cleaned
    assert "S999" not in cleaned
    assert "S404" not in cleaned


def test_validate_and_repair_curriculum_covers_all_segments() -> None:
    raw = CurriculumOutput(
        course_title="Khóa học Test",
        overview="Tổng quan",
        target_audience="Sinh viên",
        estimated_minutes=20,
        modules=[
            ModulePlan(
                module_title="Chương 1",
                lessons=[
                    LessonPlan(
                        lesson_title="Bài 1",
                        brief_goal="Học S1",
                        segment_codes=["S1", "S999"],
                    )
                ],
            )
        ],
    )

    repaired = validate_and_repair_curriculum(raw, ["S1", "S2", "S3"])
    all_assigned = [
        code
        for mod in repaired.modules
        for les in mod.lessons
        for code in les.segment_codes
    ]
    assert "S999" not in all_assigned
    assert set(all_assigned) == {"S1", "S2", "S3"}
