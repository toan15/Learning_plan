from __future__ import annotations

import json
import time
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class GeminiAPIError(Exception):
    """User-facing wrapper for Gemini API failures."""


class GeminiClient:
    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        if not api_key or not api_key.strip():
            raise GeminiAPIError(
                "Chưa cấu hình GEMINI_API_KEY. Vui lòng nhập API key trong Cài đặt hoặc file .env."
            )
        self.api_key = api_key.strip()
        self.model = (model or "gemini-2.5-flash").strip()
        self._client = genai.Client(api_key=self.api_key)

    def _call_with_retry(self, fn, max_retries: int = 3):
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                msg = str(exc).lower()
                is_transient = (
                    "429" in msg
                    or "resource_exhausted" in msg
                    or "rate limit" in msg
                    or "503" in msg
                    or "unavailable" in msg
                    or "timeout" in msg
                )
                if is_transient and attempt < max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise GeminiAPIError(self._format_error(exc)) from exc
        raise GeminiAPIError(self._format_error(last_exc))

    @staticmethod
    def _format_error(exc: Exception | None) -> str:
        if exc is None:
            return "Lỗi không xác định khi gọi Gemini API."
        text = str(exc)
        lower = text.lower()
        if "api_key_invalid" in lower or "api key not valid" in lower or "401" in lower:
            return "GEMINI_API_KEY không hợp lệ hoặc đã bị thu hồi. Vui lòng kiểm tra lại."
        if "429" in lower or "resource_exhausted" in lower:
            return "Gemini API đang chạm giới hạn tần suất (429). Vui lòng thử lại sau ít giây."
        if "404" in lower or "not found" in lower:
            return f"Không tìm thấy model Gemini đã chọn ({text}). Hãy kiểm tra tên model trong Cài đặt."
        return f"Lỗi Gemini API: {text}"

    def generate_structured(
        self,
        system_instruction: str,
        prompt: str,
        response_schema: type[T],
        temperature: float = 0.2,
    ) -> T:
        def _invoke():
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperature,
                response_mime_type="application/json",
                response_schema=response_schema,
            )
            return self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=config,
            )

        response = self._call_with_retry(_invoke)
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            if isinstance(parsed, response_schema):
                return parsed
            return response_schema.model_validate(parsed)

        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise GeminiAPIError("Gemini trả về phản hồi rỗng khi tạo dữ liệu có cấu trúc.")
        try:
            data = json.loads(raw_text)
            return response_schema.model_validate(data)
        except Exception as exc:  # noqa: BLE001
            raise GeminiAPIError(f"Không thể phân tích JSON từ Gemini: {exc}") from exc

    def ocr_image(self, image_bytes: bytes, mime_type: str, context_hint: str = "") -> str:
        prompt = (
            "Hãy trích xuất NGUYÊN VĂN toàn bộ chữ, tiêu đề, bảng biểu và công thức có trong hình ảnh này.\n"
            "Quy tắc bắt buộc:\n"
            "- Chép chính xác 100%, không tóm tắt, không tự diễn giải thêm.\n"
            "- Trình bày bảng biểu dưới dạng Markdown table.\n"
            "- Viết công thức toán/lý/hóa bằng LaTeX ($...$ cho inline, $$...$$ cho block).\n"
            "- Nếu có biểu đồ/hình minh họa có chữ chú thích, ghi ngắn gọn chú thích trong ảnh.\n"
        )
        if context_hint:
            prompt += f"\nNgữ cảnh vị trí: {context_hint}"

        def _invoke():
            part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
            return self._client.models.generate_content(
                model=self.model,
                contents=[part, prompt],
                config=types.GenerateContentConfig(temperature=0.0),
            )

        response = self._call_with_retry(_invoke)
        return (getattr(response, "text", None) or "").strip()

    def test_connection(self) -> dict:
        def _invoke():
            return self._client.models.generate_content(
                model=self.model,
                contents="Trả lời đúng 1 từ: OK",
                config=types.GenerateContentConfig(temperature=0.0),
            )

        response = self._call_with_retry(_invoke, max_retries=1)
        reply = (getattr(response, "text", None) or "").strip()
        return {
            "ok": True,
            "model": self.model,
            "message": f"Kết nối thành công tới {self.model} (Phản hồi: {reply[:40]})",
        }
