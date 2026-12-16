"""Điểm khởi chạy tool tự động học tập trên LMS Rikkei với Playwright + Gemini AI."""

from __future__ import annotations

import argparse
from playwright.sync_api import sync_playwright

from ai_helper import AIHelper
from config import CONFIG, SELECTORS
from lesson_runner import (
    run_final_mcqs,
    run_reading_and_short_answers,
    run_selected_sessions,
    run_video_with_popups,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Tool nội bộ tự động hóa quy trình học 1 lesson bằng AI + Playwright."
    )
    parser.add_argument(
        "--login-only",
        action="store_true",
        help="Chỉ mở trình duyệt để đăng nhập và lưu session vào browser_profile/.",
    )
    parser.add_argument(
        "--url",
        default=CONFIG.lms_url,
        help="URL khóa học hoặc bài học cần mở (mặc định lấy LMS_URL trong .env).",
    )
    parser.add_argument(
        "--lesson",
        default="",
        help="Tên lesson cụ thể (bỏ trống để chạy toàn bộ các buổi không bị skip).",
    )
    parser.add_argument(
        "--sessions",
        default="",
        help="Danh sách số buổi cần AI chạy, cách nhau bởi dấu phẩy (ví dụ: 3,5).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=CONFIG.user_data_dir,
            headless=CONFIG.headless,
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(args.url, wait_until="domcontentloaded")

        if args.login_only:
            print("Trình duyệt đang mở. Hãy đăng nhập xong rồi nhấn Enter ở terminal...")
            input()
            context.close()
            return

        ai = AIHelper()
        if args.lesson:
            open_sidebar = page.locator(SELECTORS.sidebar_open_btn).first
            if open_sidebar.count() > 0 and open_sidebar.is_visible():
                open_sidebar.click()

            lesson_btn = page.get_by_text(args.lesson, exact=False).first
            if lesson_btn.count() > 0 and lesson_btn.is_visible():
                print(f"Đang mở bài học: {args.lesson}")
                lesson_btn.click()

            run_video_with_popups(page, ai)
            lesson_context = run_reading_and_short_answers(page, ai)
            run_final_mcqs(page, ai, lesson_context)
            print("Hoàn tất Lesson!")
        else:
            target_set = {int(x.strip()) for x in args.sessions.split(",") if x.strip().isdigit()}
            run_selected_sessions(page, ai, target_sessions=target_set, target_url=args.url)
            print("Hoàn tất các buổi đã chọn!")

        context.close()


if __name__ == "__main__":
    main()
