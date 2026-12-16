"""Logic Playwright điều khiển LMS Rikkei qua 3 chặng của một Lesson."""

from __future__ import annotations

import re
import threading
import time
from typing import Callable
from playwright.sync_api import Page

from ai_helper import AIHelper
from config import CONFIG, SELECTORS

LogFn = Callable[[str], None]


def _check_stopped(stop_event: threading.Event | None) -> None:
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("Người dùng đã bấm Dừng.")


def _click_if_enabled(page: Page, selector: str) -> bool:
    locator = page.locator(selector).first
    if locator.count() > 0 and locator.is_visible() and locator.is_enabled():
        if locator.get_attribute("aria-current") == "step":
            return True
        try:
            locator.click(timeout=5000)
        except Exception:
            locator.evaluate("el => el.click()")
        return True
    return False


def _is_step_completed(page: Page, tab_selector: str) -> bool:
    """Tab trên header có class màu emerald khi chặng đó đã hoàn thành."""
    tab = page.locator(tab_selector).first
    if tab.count() == 0:
        return False
    cls = tab.get_attribute("class") or ""
    return "emerald" in cls


def _configure_youtube_player(page: Page, yt_el, yt_frame, log: LogFn) -> None:
    """Bật phụ đề (CC) và chỉnh tốc độ phát lên 3x (hoặc 2x nếu không có 3x)."""
    try:
        # Di chuột vào khung video để hiện thanh điều khiển YouTube
        box = yt_el.bounding_box()
        if box:
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            time.sleep(0.4)

        # Bật phụ đề CC nếu đang tắt
        cc_btn = yt_frame.locator("button.ytp-subtitles-button").first
        if cc_btn.count() > 0 and cc_btn.get_attribute("aria-pressed") == "false":
            cc_btn.click()
            time.sleep(0.3)

        # Mở Cài đặt -> Tốc độ -> chọn 3x (fallback 2x)
        settings_btn = yt_frame.locator("button.ytp-settings-button").first
        if settings_btn.count() > 0 and settings_btn.is_visible():
            settings_btn.click()
            time.sleep(0.4)
            speed_menu = yt_frame.locator(
                '.ytp-menuitem:has-text("Tốc độ"), .ytp-menuitem:has-text("Playback speed")'
            ).first
            if speed_menu.count() > 0 and speed_menu.is_visible():
                speed_menu.click()
                time.sleep(0.4)
                for target_speed in ["3", "3x", "2", "2x"]:
                    opt = yt_frame.locator(
                        f'.ytp-menuitem-label:text-is("{target_speed}")'
                    ).first
                    if opt.count() > 0 and opt.is_visible():
                        opt.click()
                        log(f"[1/3] Đã chỉnh tốc độ video: {target_speed}x & bật phụ đề.")
                        break
            # Đóng menu settings nếu vẫn mở
            if yt_frame.locator(".ytp-settings-menu").first.is_visible():
                settings_btn.click()
    except Exception:
        pass


def _read_youtube_captions(yt_frame) -> str:
    """Đọc dòng phụ đề hiện tại trên trình phát YouTube."""
    try:
        segs = yt_frame.locator(".ytp-caption-segment")
        count = segs.count()
        if count == 0:
            return ""
        parts = [segs.nth(i).inner_text().strip() for i in range(count)]
        return " ".join(p for p in parts if p).strip()
    except Exception:
        return ""


def _complete_video_via_api(page: Page, log: LogFn) -> bool:
    """Hoàn thành nhanh chặng Video qua API nội bộ của trang LMS (fallback về UI nếu lỗi)."""
    try:
        result = page.evaluate(
            """async () => {
                const base = 'https://lms-student.rikkei.edu.vn';
                const parts = location.pathname.split('/lessons/');
                if (parts.length < 2) return { ok: false, reason: 'no_lesson_id' };
                const lessonId = parts[1].split(/[/?#]/)[0];

                let token = null;
                for (const store of [localStorage, sessionStorage]) {
                    for (let i = 0; i < store.length && !token; i++) {
                        const v = store.getItem(store.key(i));
                        if (v && /^ey[A-Za-z0-9_-]+\\.ey/.test(v)) { token = v; break; }
                        try {
                            const o = JSON.parse(v);
                            for (const k in o) {
                                if (typeof o[k] === 'string' && /^ey[A-Za-z0-9_-]+\\.ey/.test(o[k])) {
                                    token = o[k];
                                    break;
                                }
                            }
                        } catch (e) {}
                    }
                    if (token) break;
                }
                if (!token) return { ok: false, reason: 'no_token' };

                const api = async (m, u, b) => {
                    const r = await fetch(base + u, {
                        method: m,
                        credentials: 'include',
                        headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
                        body: b ? JSON.stringify(b) : undefined
                    });
                    const j = await r.json().catch(() => ({}));
                    return { status: r.status, body: j };
                };

                const progRes = await api('GET', '/v1/student/progress/lessons/' + lessonId);
                const prog = progRes.body && progRes.body.data;
                const questions = ((prog && prog.lesson && prog.lesson.video && prog.lesson.video.questions) || [])
                    .filter(q => q.options && q.options.length);

                if (questions.length === 0) {
                    await api('POST', '/v1/student/progress/lessons/' + lessonId + '/video', {
                        answers: [], watchPercent: 100
                    });
                } else {
                    const chosen = {};
                    const idx = {};
                    questions.forEach(q => { idx[q._id] = 0; });
                    const maxOpt = Math.max(1, ...questions.map(q => q.options.length));

                    for (let round = 0; round < maxOpt && Object.keys(chosen).length < questions.length; round++) {
                        const answers = questions.map(q => ({
                            questionId: q._id,
                            selectedOptionIds: [chosen[q._id] || q.options[idx[q._id]]._id],
                            blankAnswers: [], matchedPairs: [], orderedBlockIds: []
                        }));
                        await api('POST', '/v1/student/progress/lessons/' + lessonId + '/video', {
                            answers, watchPercent: 100
                        });
                        const after = (await api('GET', '/v1/student/progress/lessons/' + lessonId)).body.data;
                        const correct = new Set((after.progress.components.video.correctQuestionIds) || []);
                        questions.forEach(q => {
                            if (correct.has(q._id)) {
                                if (!chosen[q._id]) chosen[q._id] = q.options[idx[q._id]]._id;
                            } else {
                                idx[q._id] = Math.min(idx[q._id] + 1, q.options.length - 1);
                            }
                        });
                        if (correct.size === questions.length) break;
                    }
                }

                const fin = (await api('GET', '/v1/student/progress/lessons/' + lessonId))
                    .body.data.progress.components.video;
                const correctCount = fin && fin.correctQuestionIds ? fin.correctQuestionIds.length : 0;
                const isDone = Boolean(
                    fin && (fin.done || (fin.watchPercent >= 100 && correctCount >= questions.length))
                );
                return {
                    ok: isDone,
                    watchPercent: fin ? fin.watchPercent : 0,
                    correct: correctCount,
                    total: questions.length
                };
            }"""
        )
        if result and result.get("ok"):
            log(
                f"[1/3] Xong chặng Video qua API: {result.get('correct')}/{result.get('total')} câu đúng, "
                f"watchPercent={result.get('watchPercent')}%."
            )
            page.reload(wait_until="domcontentloaded")
            # Chờ React render lại sau khi F5; nếu web tự chuyển sang Bài đọc thì không bấm Hoàn thành chặng nữa
            for _ in range(20):
                reading_tab = page.locator(SELECTORS.tab_reading).first
                if reading_tab.count() > 0 and reading_tab.get_attribute("aria-current") == "step":
                    break
                if page.locator(SELECTORS.reading_iframe).count() > 0:
                    break
                next_btn = page.locator(SELECTORS.footer_next_stage_btn).first
                if next_btn.count() > 0 and next_btn.is_visible() and next_btn.is_enabled():
                    next_btn.click()
                    time.sleep(0.8)
                    break
                if reading_tab.count() > 0 and reading_tab.is_visible() and reading_tab.is_enabled():
                    reading_tab.click()
                    time.sleep(0.8)
                    break
                time.sleep(0.5)
            return True
        log(f"[1/3] API video chưa hoàn thành ({result}) -> chuyển sang phát video.")
    except Exception as exc:
        log(f"[1/3] API video fallback sang giao diện ({exc})")
    return False


def run_video_with_popups(
    page: Page,
    ai: AIHelper,
    log: LogFn = print,
    stop_event: threading.Event | None = None,
) -> None:
    """Chặng 1: Hoàn thành video nhanh qua API (fallback về UI nếu cần)."""
    log("[1/3] Bắt đầu chặng Video...")
    _click_if_enabled(page, SELECTORS.tab_video)
    time.sleep(1.0)

    if _is_step_completed(page, SELECTORS.tab_video):
        log("[1/3] Chặng Video đã hoàn thành từ trước.")
        _click_if_enabled(page, SELECTORS.footer_next_stage_btn)
        return

    if _complete_video_via_api(page, log):
        return

    yt_el = page.locator(SELECTORS.youtube_iframe).first
    yt_frame = page.frame_locator(SELECTORS.youtube_iframe).first
    try:
        yt_el.wait_for(state="visible", timeout=10000)
        time.sleep(1.5)
        play_btn = yt_frame.locator(SELECTORS.youtube_play_btn).first
        if play_btn.count() > 0 and play_btn.is_visible():
            play_btn.click()
        else:
            box = yt_el.bounding_box()
            if box:
                page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        time.sleep(0.8)
        _configure_youtube_player(page, yt_el, yt_frame, log)
    except Exception:
        pass

    wrong_choices: list[str] = []
    last_question = ""
    subtitle_lines: list[str] = []

    while True:
        _check_stopped(stop_event)

        # Ghi nhận phụ đề đang chạy trên video
        cap = _read_youtube_captions(yt_frame)
        if cap and (not subtitle_lines or subtitle_lines[-1] != cap):
            subtitle_lines.append(cap)
            if len(subtitle_lines) > 120:
                subtitle_lines = subtitle_lines[-120:]

        next_btn = page.locator(SELECTORS.footer_next_stage_btn).first
        if next_btn.count() > 0 and next_btn.is_visible() and next_btn.is_enabled():
            log("[1/3] Đã đủ điều kiện qua chặng Video.")
            next_btn.click()
            break

        popup = page.locator(SELECTORS.video_quiz_popup).first
        if popup.count() > 0 and popup.is_visible():
            question_text = popup.inner_text().strip()
            if question_text != last_question:
                wrong_choices = []
                last_question = question_text

            screenshot_bytes = popup.screenshot()
            answer, analysis = ai.answer_video_popup_mcq(
                question_text=question_text,
                subtitle_context="\n".join(subtitle_lines),
                image_bytes=screenshot_bytes,
                wrong_choices=wrong_choices or None,
            )
            log(f"  -> Popup quiz: chọn '{answer}'")
            if analysis:
                log(f"     Lý do: {analysis[:120]}")

            popup.get_by_text(answer, exact=False).first.click()
            time.sleep(0.3)
            _click_if_enabled(page, SELECTORS.video_quiz_submit_btn)
            wrong_choices.append(answer)
            time.sleep(1.5)

        time.sleep(0.8)


def run_reading_and_short_answers(
    page: Page,
    ai: AIHelper,
    log: LogFn = print,
    stop_event: threading.Event | None = None,
) -> str:
    """Chặng 2: Đọc bài trong iframe, cuộn xuống cuối và điền lần lượt 3 câu TipTap."""
    log("[2/3] Bắt đầu chặng Bài đọc & 3 câu hỏi...")
    reading_tab = page.locator(SELECTORS.tab_reading).first
    reading_tab.wait_for(state="visible", timeout=15000)
    if reading_tab.get_attribute("aria-current") != "step":
        _click_if_enabled(page, SELECTORS.tab_reading)
        time.sleep(1.0)

    reading_iframe_el = page.locator(SELECTORS.reading_iframe).first
    reading_panel_el = page.locator(SELECTORS.reading_panel).first

    # Chờ iframe bài đọc HOẶC panel câu hỏi bài đọc xuất hiện (một số bài đọc render trực tiếp không dùng /api/reading-html)
    for attempt in range(40):
        _check_stopped(stop_event)
        if reading_iframe_el.count() > 0 and reading_iframe_el.is_visible():
            break
        if reading_panel_el.count() > 0 and reading_panel_el.is_visible():
            break
        if attempt in (10, 20):
            if not _click_if_enabled(page, SELECTORS.footer_next_stage_btn):
                _click_if_enabled(page, SELECTORS.tab_reading)
        time.sleep(0.5)

    if reading_iframe_el.count() > 0 and reading_iframe_el.is_visible():
        reading_frame = page.frame_locator(SELECTORS.reading_iframe).first
        lesson_context = reading_frame.locator("body").inner_text().strip()
        box = reading_iframe_el.bounding_box()
        if box:
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    else:
        any_iframe = page.locator("main iframe").first
        if any_iframe.count() > 0 and any_iframe.is_visible():
            lesson_context = page.frame_locator("main iframe").first.locator("body").inner_text().strip()
            box = any_iframe.bounding_box()
            if box:
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        else:
            lesson_context = page.locator("main").first.inner_text().strip()

    for _ in range(CONFIG.scroll_steps):
        _check_stopped(stop_event)
        page.mouse.wheel(0, 500)
        time.sleep(CONFIG.scroll_delay_sec)

    if _is_step_completed(page, SELECTORS.tab_reading):
        log("[2/3] Chặng Bài đọc đã đạt từ trước.")
        _click_if_enabled(page, SELECTORS.footer_next_stage_btn)
        return lesson_context

    tabs = page.locator(SELECTORS.reading_question_tabs)
    total_tabs = min(tabs.count(), 3) or 3

    for idx in range(total_tabs):
        _check_stopped(stop_event)
        if idx < tabs.count():
            tabs.nth(idx).click()
            time.sleep(0.4)

        panel_text = page.locator(SELECTORS.reading_panel).first.inner_text().strip()
        answer = ai.answer_single_reading_question(lesson_context, panel_text)
        log(f"  -> Câu {idx + 1}: {answer[:60]}...")

        editor = page.locator(SELECTORS.tiptap_editor).first
        editor.click()
        editor.fill(answer)
        time.sleep(0.3)

        if idx < total_tabs - 1:
            _click_if_enabled(page, SELECTORS.reading_next_q_btn)
        else:
            _click_if_enabled(page, SELECTORS.reading_submit_btn)

    next_btn = page.locator(SELECTORS.footer_next_stage_btn).first
    next_btn.wait_for(state="visible", timeout=30000)
    for _ in range(20):
        _check_stopped(stop_event)
        if next_btn.is_enabled():
            next_btn.click()
            break
        time.sleep(1.5)

    log("[2/3] Hoàn thành chặng Bài đọc.")
    return lesson_context


def run_final_mcqs(
    page: Page,
    ai: AIHelper,
    lesson_context: str,
    log: LogFn = print,
    stop_event: threading.Event | None = None,
) -> None:
    """Chặng 3: Trả lời lần lượt 5 câu trắc nghiệm (Câu 1/5 -> Câu 5/5)."""
    log("[3/3] Bắt đầu chặng 5 câu trắc nghiệm cuối bài...")
    _click_if_enabled(page, SELECTORS.tab_quiz)
    time.sleep(1.0)

    if _is_step_completed(page, SELECTORS.tab_quiz):
        log("[3/3] Chặng Trắc nghiệm đã đạt từ trước.")
        _click_if_enabled(page, SELECTORS.footer_finish_lesson_btn)
        return

    # Nếu đang hiện nút "Làm lại" từ lần nộp trước thì bấm để bắt đầu lượt mới
    _click_if_enabled(page, 'button:has-text("Làm lại")')
    time.sleep(0.6)

    for attempt in range(3):
        _check_stopped(stop_event)
        log(f"[3/3] Làm bài trắc nghiệm lượt {attempt + 1}/3...")

        for idx in range(5):
            _check_stopped(stop_event)
            option_btns = page.locator(SELECTORS.mcq_option_btn)
            option_btns.first.wait_for(state="visible", timeout=15000)

            options = [
                option_btns.nth(i).inner_text().replace("\n", " ").strip()
                for i in range(option_btns.count())
            ]
            question_card = option_btns.first.locator("xpath=../..")
            question_area = question_card.inner_text().strip()

            choice_idx, analysis = ai.answer_single_mcq(lesson_context, question_area, options)
            log(f"  -> Câu {idx + 1}/5: chọn [{choice_idx}] {options[choice_idx][:60]}")
            if analysis:
                log(f"     Lý do: {analysis[:140]}")
            option_btns.nth(choice_idx).click()
            time.sleep(0.4)

            if idx < 4:
                _click_if_enabled(page, SELECTORS.mcq_next_btn)
                time.sleep(0.4)
            else:
                _click_if_enabled(page, SELECTORS.mcq_submit_btn)

        time.sleep(2.0)
        retry_btn = page.locator('button:has-text("Làm lại")').first
        if retry_btn.count() > 0 and retry_btn.is_visible() and retry_btn.is_enabled():
            log(f"[3/3] Chưa đạt ở lượt {attempt + 1}/3 -> bấm 'Làm lại'...")
            retry_btn.click()
            time.sleep(1.0)
            continue
        break

    time.sleep(1.0)
    _click_if_enabled(page, SELECTORS.footer_finish_lesson_btn)
    # Chờ popup "Qua màn!" hiện ra và bấm "Bài tiếp theo →" để mở khóa & chuyển sang bài kế
    next_lesson_btn = page.locator('button:has-text("Bài tiếp theo")').first
    try:
        next_lesson_btn.wait_for(state="visible", timeout=5000)
        next_lesson_btn.click()
        time.sleep(1.2)
    except Exception:
        pass
    log("[3/3] Đã nộp 5 câu trắc nghiệm cuối bài.")


def _ensure_sidebar_open(page: Page) -> None:
    if _click_if_enabled(page, SELECTORS.sidebar_open_btn):
        time.sleep(0.5)


def _wait_for_course_ready(
    page: Page,
    target_url: str = CONFIG.lms_url,
    log: LogFn = print,
    stop_event: threading.Event | None = None,
) -> None:
    """Chờ SPA tải xong; nếu bị chuyển về login/dashboard thì chờ đăng nhập rồi vào thẳng khóa học."""
    notified_login = False
    navigated_to_courses = False
    navigated_to_target = False

    while True:
        _check_stopped(stop_event)

        if (
            page.locator(SELECTORS.session_btn).count() > 0
            or page.locator(SELECTORS.sidebar).count() > 0
            or page.locator(SELECTORS.sidebar_open_btn).count() > 0
        ):
            break

        current_url = page.url.lower()
        is_logged_in_landing = (
            "/dashboard" in current_url
            or current_url.rstrip("/").endswith("/courses")
        )

        if is_logged_in_landing:
            if "/courses/" in target_url and target_url.lower() not in current_url and not navigated_to_target:
                log(f"Đã đăng nhập -> đang truy cập khóa học: {target_url}")
                navigated_to_target = True
                page.goto(target_url, wait_until="domcontentloaded")
                time.sleep(2.0)
                continue

            if "/dashboard" in current_url and not navigated_to_courses:
                log("Đang ở Dashboard -> chuyển sang trang danh sách khóa học (/courses)...")
                navigated_to_courses = True
                page.goto("https://lms-student.rikkei.edu.vn/courses", wait_until="domcontentloaded")
                time.sleep(2.0)
                continue

            course_link = page.locator('a[href*="/courses/"]').first
            if course_link.count() > 0 and course_link.is_visible():
                log("Đang mở khóa học...")
                course_link.click()
                time.sleep(2.0)
                continue

        if not notified_login:
            log(
                "⏳ Chưa thấy mục lục khóa học (có thể cần đăng nhập / xác nhận CAPTCHA). "
                "Hãy thao tác trực tiếp trên cửa sổ Chrome, tool sẽ tự chạy tiếp khi vào bài học..."
            )
            notified_login = True

        time.sleep(1.5)

    _ensure_sidebar_open(page)
    page.locator(SELECTORS.session_btn).first.wait_for(state="visible", timeout=30000)


def _get_session_block(page: Page, session_btn):
    """Tìm phần tử cha bao trọn đúng 1 buổi (chỉ chứa 1 nút Buổi)."""
    handle = session_btn.evaluate_handle(
        """(btn) => {
            let el = btn.parentElement;
            while (el && el.parentElement) {
                const buoiCount = Array.from(el.parentElement.querySelectorAll('button'))
                    .filter(b => b.textContent && b.textContent.includes('Buổi ')).length;
                if (buoiCount > 1) return el;
                el = el.parentElement;
            }
            return btn.parentElement;
        }"""
    )
    return handle.as_element()


def _is_lesson_checked(lbtn) -> bool:
    """Kiểm tra xem dòng Lesson đã có dấu tích V xanh (emerald/green/check) chưa."""
    html = lbtn.evaluate("el => (el.parentElement || el).innerHTML")
    lower = html.lower()
    return ("emerald" in lower or "green" in lower) and (
        "check" in lower or "<path" in lower
    )


def run_selected_sessions(
    page: Page,
    ai: AIHelper,
    target_sessions: set[int],
    target_url: str = CONFIG.lms_url,
    log: LogFn = print,
    stop_event: threading.Event | None = None,
) -> None:
    """Chỉ chạy đúng các buổi được người dùng tick chọn trong tool."""
    if not target_sessions:
        log("Chưa chọn buổi nào. Hãy tick ít nhất 1 Buổi để AI chạy.")
        return

    _wait_for_course_ready(page, target_url=target_url, log=log, stop_event=stop_event)
    session_btns = page.locator(SELECTORS.session_btn)
    total_sessions = session_btns.count()
    log(f"Bắt đầu chạy các buổi đã chọn: {sorted(target_sessions)}")

    for i in range(total_sessions):
        _check_stopped(stop_event)
        _ensure_sidebar_open(page)

        btn = page.locator(SELECTORS.session_btn).nth(i)
        if not btn.is_visible():
            continue
        title = btn.inner_text().replace("\n", " ").strip()
        match = re.search(r"Buổi\s+(\d+)", title)
        if not match:
            continue
        session_num = int(match.group(1))

        if session_num not in target_sessions:
            continue

        if btn.is_disabled():
            log(f"🔒 Buổi {session_num} đang bị khóa, không thể mở.")
            continue

        session_block = _get_session_block(page, btn)
        log(f"▶ Mở Buổi {session_num}: {title}")
        btn.scroll_into_view_if_needed()

        has_lessons = session_block.evaluate(
            "el => Array.from(el.querySelectorAll('button')).some(b => b.textContent && b.textContent.includes('Lesson '))"
        )
        if not has_lessons:
            btn.click()
            time.sleep(0.8)
            session_block = _get_session_block(page, page.locator(SELECTORS.session_btn).nth(i))

        lesson_indices = session_block.evaluate(
            """(el) => {
                const btns = Array.from(el.querySelectorAll('button'));
                return btns
                    .map((b, idx) => ({ idx, text: b.textContent || '' }))
                    .filter(x => x.text.includes('Lesson '))
                    .map(x => x.idx);
            }"""
        )

        if not lesson_indices:
            log(f"  Buổi {session_num} không có Lesson trắc nghiệm/video.")
            continue

        for k in range(len(lesson_indices)):
            _check_stopped(stop_event)
            _ensure_sidebar_open(page)
            cur_btn = page.locator(SELECTORS.session_btn).nth(i)
            cur_block = _get_session_block(page, cur_btn)
            lesson_el = cur_block.query_selector_all("button")
            target_lessons = [b for b in lesson_el if "Lesson " in (b.inner_text() or "")]
            if k >= len(target_lessons):
                break
            lbtn = target_lessons[k]

            if not lbtn.is_visible() or lbtn.is_disabled():
                continue

            ltitle = lbtn.inner_text().replace("\n", " ").strip()
            if _is_lesson_checked(lbtn):
                log(f"  ✅ Bỏ qua {ltitle} (đã tích V).")
                continue

            log(f"  -> Click mở: {ltitle}")
            prev_url = page.url
            lbtn.scroll_into_view_if_needed()
            lbtn.click()
            for _ in range(15):
                if page.url != prev_url and "/lessons/" in page.url:
                    break
                time.sleep(0.4)
            # Chờ thanh nav Video/Bài đọc/Trắc nghiệm của bài mới render xong hẳn
            page.locator(SELECTORS.tab_video).first.wait_for(state="visible", timeout=15000)
            time.sleep(0.8)

            if (
                _is_step_completed(page, SELECTORS.tab_video)
                and _is_step_completed(page, SELECTORS.tab_reading)
                and _is_step_completed(page, SELECTORS.tab_quiz)
            ):
                log(f"  ✅ {ltitle} đã hoàn thành đủ 3 chặng, bỏ qua.")
                continue

            run_video_with_popups(page, ai, log=log, stop_event=stop_event)
            ctx = run_reading_and_short_answers(page, ai, log=log, stop_event=stop_event)
            run_final_mcqs(page, ai, ctx, log=log, stop_event=stop_event)
            log(f"  <- Xong: {ltitle}")

