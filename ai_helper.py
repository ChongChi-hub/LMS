"""Module gọi Gemini API để đọc hiểu câu hỏi và trả về đáp án dạng JSON."""

from __future__ import annotations

import json
import time
from typing import Any, Type
from google import genai
from google.genai import types
from pydantic import BaseModel

from config import CONFIG

FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


class VideoPopupAnswer(BaseModel):
    analysis: str
    answer_text: str


class ReadingQuestionAnswer(BaseModel):
    key_points: list[str]
    answer: str


class FinalMcqAnswer(BaseModel):
    evidence_from_reading: str
    analysis: str
    choice_index: int


class AIHelper:
    """Wrapper gọi Gemini hỗ trợ cả text và ảnh chụp màn hình (Vision)."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        key = api_key or CONFIG.gemini_api_key
        if not key:
            raise ValueError(
                "Thiếu GEMINI_API_KEY. Hãy tạo file .env từ .env.example và điền API key."
            )
        self.client = genai.Client(api_key=key)
        self.model = model or CONFIG.gemini_model

    def _generate_json(
        self,
        prompt: str,
        schema: Type[BaseModel],
        image_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        contents: list[Any] = [prompt]
        if image_bytes is not None:
            contents.append(
                types.Part.from_bytes(data=image_bytes, mime_type="image/png")
            )

        models_to_try = [self.model] + [m for m in FALLBACK_MODELS if m != self.model]
        last_exc: Exception | None = None

        for model_name in models_to_try:
            for attempt in range(3):
                try:
                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=schema,
                            temperature=0.0,
                        ),
                    )
                    if getattr(response, "parsed", None) is not None:
                        return response.parsed.model_dump()
                    return json.loads(response.text)
                except json.JSONDecodeError as exc:
                    last_exc = exc
                    time.sleep(1.0)
                    continue
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    if any(
                        code in msg
                        for code in (
                            "500",
                            "502",
                            "503",
                            "504",
                            "429",
                            "INTERNAL",
                            "UNAVAILABLE",
                            "RESOURCE_EXHAUSTED",
                        )
                    ):
                        time.sleep(2.0 * (attempt + 1))
                        continue
                    raise

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("Không thể gọi Gemini API.")

    def answer_video_popup_mcq(
        self,
        question_text: str,
        subtitle_context: str = "",
        image_bytes: bytes | None = None,
        wrong_choices: list[str] | None = None,
    ) -> tuple[str, str]:
        """Đọc phụ đề video + popup để chọn đáp án chính xác nhất."""
        avoid_note = ""
        if wrong_choices:
            avoid_note = f"\nCác đáp án sau ĐÃ SAI, tuyệt đối không chọn lại: {wrong_choices}"

        sub_block = (
            f"\n--- PHỤ ĐỀ VIDEO ĐÃ GHI NHẬN ---\n{subtitle_context[-15000:]}\n"
            if subtitle_context
            else ""
        )

        prompt = (
            "Bạn đang giải câu hỏi trắc nghiệm xuất hiện giữa video bài học.\n"
            "Hãy đọc kỹ PHỤ ĐỀ VIDEO (nếu có), NỘI DUNG POPUP và ảnh đính kèm.\n"
            "Phân tích ngắn gọn rồi trả về JSON đúng cấu trúc:\n"
            '{"analysis": "lý do ngắn gọn dựa trên phụ đề/câu hỏi", '
            '"answer_text": "nội dung chính xác của đáp án đúng nhất"}'
            f"{avoid_note}\n"
            f"{sub_block}\n"
            f"--- NỘI DUNG POPUP ---\n{question_text}"
        )
        data = self._generate_json(prompt, schema=VideoPopupAnswer, image_bytes=image_bytes)
        return str(data["answer_text"]).strip(), str(data.get("analysis", "")).strip()

    def answer_single_reading_question(
        self, reading_content: str, question_text: str
    ) -> str:
        """Dựa vào nội dung bài đọc để viết câu trả lời đầy đủ, chi tiết nhất nhằm đạt điểm tối đa 100%."""
        prompt = (
            "Bạn là học viên xuất sắc đang trả lời câu hỏi tự luận kiểm tra bài đọc (được chấm điểm bởi AI, yêu cầu đạt 100/100).\n"
            "Hãy đọc thật kỹ NỘI DUNG BÀI ĐỌC và CÂU HỎI, liệt kê đầy đủ mọi ý chính, "
            "tiêu chí, định nghĩa, lưu ý và ví dụ cụ thể trong bài đọc có liên quan đến câu hỏi.\n"
            "Sau đó tổng hợp thành một câu trả lời **đầy đủ, chi tiết nhất có thể**, "
            "mạch lạc, dùng đúng thuật ngữ trong bài đọc, không bỏ sót bất kỳ ý phụ nào.\n"
            'Trả về JSON dạng: {"key_points": ["ý 1", "ý 2", ...], "answer": "câu trả lời chi tiết đầy đủ nhất"}\n\n'
            f"--- NỘI DUNG BÀI ĐỌC ---\n{reading_content[:40000]}\n\n"
            f"--- CÂU HỎI ---\n{question_text}"
        )
        data = self._generate_json(prompt, schema=ReadingQuestionAnswer)
        return str(data["answer"]).strip()

    def answer_single_mcq(
        self, lesson_context: str, question_text: str, options: list[str]
    ) -> tuple[int, str]:
        """Phân tích kỹ bài đọc + 4 đáp án rồi trả về (choice_index, analysis)."""
        numbered = "\n".join(f"{i}: {opt}" for i, opt in enumerate(options))
        prompt = (
            "Bạn là chuyên gia giải bài kiểm tra chính xác 100%. "
            "Hãy đọc thật kỹ NỘI DUNG BÀI HỌC, sau đó đối chiếu từng lựa chọn 0, 1, 2, 3 "
            "với câu hỏi để chọn đáp án chính xác nhất.\n"
            "BẮT BUỘC phân tích trước rồi mới chọn index, trả về JSON đúng cấu trúc:\n"
            '{"evidence_from_reading": "ý liên quan trong bài đọc", '
            '"analysis": "giải thích ngắn tại sao chọn đáp án này và loại các đáp án kia", '
            '"choice_index": 0}\n\n'
            f"--- NỘI DUNG BÀI HỌC ---\n{lesson_context[:40000]}\n\n"
            f"--- CÂU HỎI ---\n{question_text}\n\n"
            f"--- CÁC LỰA CHỌN ---\n{numbered}"
        )
        data = self._generate_json(prompt, schema=FinalMcqAnswer)
        idx = int(data["choice_index"])
        idx = max(0, min(idx, len(options) - 1))
        analysis = str(data.get("analysis", "")).strip()
        return idx, analysis
