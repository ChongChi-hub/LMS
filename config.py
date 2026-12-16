"""Cấu hình URL, model AI và các selector thực tế của LMS Rikkei."""

from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Selectors:
    """Selector thực tế lấy từ https://lms-student.rikkei.edu.vn."""

    # Sidebar / điều hướng bài học (hoạt động cả ở trang Chi tiết môn học lẫn trang Lesson)
    sidebar: str = "aside#study-outline"
    sidebar_open_btn: str = 'button[aria-label="Mở mục lục môn học"]'
    session_btn: str = 'button:has-text("Buổi "):visible'
    lesson_btn: str = 'button:has-text("Lesson "):visible'
    lesson_item_text: str = ""

    # 3 tab chặng trên header
    tab_video: str = 'header button:has-text("Video")'
    tab_reading: str = 'header button:has-text("Bài đọc")'
    tab_quiz: str = 'header button:has-text("Trắc nghiệm")'

    # Nút footer chuyển chặng / hoàn thành
    footer_next_stage_btn: str = 'footer button:has-text("Hoàn thành chặng")'
    footer_finish_lesson_btn: str = 'footer button:has-text("Hoàn thành bài học")'

    # Chặng 1: Video (YouTube embed iframe) & popup quiz (nếu có)
    youtube_iframe: str = 'iframe[src*="youtube.com/embed/"]'
    youtube_play_btn: str = ".ytp-large-play-button"
    video_quiz_popup: str = (
        '[role="dialog"], [aria-modal="true"], '
        'div.fixed:has(button:has-text("Nộp đáp án"))'
    )
    video_quiz_submit_btn: str = (
        'button:has-text("Nộp đáp án"), button:has-text("Xác nhận"), button:has-text("Tiếp tục")'
    )

    # Chặng 2: Bài đọc (iframe) & 3 câu hỏi tự luận (TipTap ProseMirror)
    reading_iframe: str = 'iframe[src*="/api/reading-html"]'
    reading_panel: str = 'aside:has-text("CÂU HỎI KIỂM TRA BÀI ĐỌC")'
    reading_question_tabs: str = 'aside:has-text("CÂU HỎI KIỂM TRA BÀI ĐỌC") button[role="tab"]'
    tiptap_editor: str = 'div.tiptap.ProseMirror[contenteditable="true"]'
    reading_next_q_btn: str = 'button:has-text("Câu tiếp")'
    reading_submit_btn: str = 'button:has-text("Nộp bài đọc")'

    # Chặng 3: 5 câu hỏi trắc nghiệm cuối bài (hiển thị từng câu 1/5)
    mcq_option_btn: str = "button.min-h-10.rounded-lg.border"
    mcq_next_btn: str = 'button:has-text("Câu sau")'
    mcq_submit_btn: str = 'button:has-text("Nộp đáp án")'


@dataclass(frozen=True)
class AppConfig:
    lms_url: str = os.getenv("LMS_URL", "https://lms-student.rikkei.edu.vn/dashboard")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
    headless: bool = os.getenv("HEADLESS", "false").lower() == "true"
    user_data_dir: str = "./browser_profile"
    poll_interval_sec: float = 2.0
    scroll_steps: int = 18
    scroll_delay_sec: float = 0.4


SELECTORS = Selectors()
CONFIG = AppConfig()
