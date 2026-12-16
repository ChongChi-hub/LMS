"""Giao diện cửa sổ (Local Web App mở bằng Chrome App Mode) cho LMS AI Auto-Learner."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import threading
import webbrowser
from playwright.sync_api import sync_playwright

from ai_helper import AIHelper
from config import CONFIG, SELECTORS
from lesson_runner import (
    run_final_mcqs,
    run_reading_and_short_answers,
    run_selected_sessions,
    run_video_with_popups,
)

HOST = "127.0.0.1"
PORT = 8765

HTML_PAGE = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LMS AI Auto-Learner</title>
  <style>
    :root {
      --bg: #f4f6fb;
      --card: #ffffff;
      --text: #0f172a;
      --muted: #64748b;
      --border: #e2e8f0;
      --primary: #4b51c4;
      --primary-hover: #3c41a8;
      --danger: #dc2626;
      --secondary: #e2e8f0;
    }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { margin: 0; padding: 18px; background: var(--bg); color: var(--text); }
    .container { max-width: 800px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04); }
    h1 { margin: 0 0 4px; font-size: 19px; }
    .subtitle { margin: 0; color: var(--muted); font-size: 13px; }
    .grid { display: grid; grid-template-columns: 160px 1fr; gap: 10px 12px; align-items: center; margin-top: 12px; }
    label { font-size: 13px; font-weight: 600; color: #334155; }
    input[type="text"], select {
      width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px;
      font-size: 13px; outline: none; background: #fff;
    }
    input[type="text"]:focus, select:focus { border-color: var(--primary); }
    .checkbox-row { grid-column: 2; display: flex; align-items: center; gap: 8px; font-size: 13px; color: #334155; }
    .skip-header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
    .skip-tools { display: flex; gap: 6px; }
    .btn-mini { padding: 5px 10px; font-size: 12px; border-radius: 6px; background: var(--secondary); color: var(--text); font-weight: 600; border: none; cursor: pointer; }
    .skip-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; }
    .skip-item {
      display: flex; align-items: center; gap: 6px; padding: 6px 8px; border: 1px solid var(--border);
      border-radius: 8px; font-size: 12px; cursor: pointer; user-select: none; background: #f8fafc;
    }
    .skip-item input { margin: 0; cursor: pointer; }
    .skip-item.checked { background: #e0e7ff; border-color: #818cf8; color: #3730a3; font-weight: 600; }
    .actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    button.main-btn {
      border: none; border-radius: 8px; padding: 9px 14px; font-size: 13px; font-weight: 600;
      cursor: pointer; transition: 0.15s;
    }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-primary { background: var(--primary); color: #fff; }
    .btn-primary:hover:not(:disabled) { background: var(--primary-hover); }
    .btn-secondary { background: var(--secondary); color: var(--text); }
    .btn-danger { background: var(--danger); color: #fff; }
    .status-pill {
      margin-left: auto; font-size: 12px; font-weight: 600; padding: 5px 10px;
      border-radius: 999px; background: #e0e7ff; color: #3730a3;
    }
    .log-box {
      width: 100%; height: 220px; background: #0f172a; color: #e2e8f0; border-radius: 8px;
      padding: 12px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px; line-height: 1.5; overflow-y: auto; white-space: pre-wrap;
    }
  </style>
</head>
<body>
  <div class="container">
    <div class="card">
      <h1>LMS AI Auto-Learner</h1>
      <p class="subtitle">Tự động hóa bài học (Video → Bài đọc & 3 câu hỏi → 5 câu trắc nghiệm)</p>

      <div class="grid">
        <label for="url">URL khóa học / bài học</label>
        <input id="url" type="text" value="__DEFAULT_URL__" />

        <label for="lesson">Tên Lesson (tuỳ chọn)</label>
        <input id="lesson" type="text" placeholder="Để trống để chạy các buổi đã tick bên dưới" value="__DEFAULT_LESSON__" />

        <label for="model">Model AI</label>
        <select id="model">
          <option value="gemini-3-flash-preview">gemini-3-flash-preview</option>
          <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
          <option value="gemini-3.1-pro-preview">gemini-3.1-pro-preview</option>
        </select>

        <div class="checkbox-row">
          <input id="useExisting" type="checkbox" checked />
          <label for="useExisting" style="font-weight: 400;">Dùng Chrome đang mở sẵn (giữ nguyên đăng nhập, không mất session)</label>
        </div>

        <div class="checkbox-row">
          <input id="headless" type="checkbox" __DEFAULT_HEADLESS__ />
          <label for="headless" style="font-weight: 400;">Chạy ẩn trình duyệt (Headless)</label>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="skip-header">
        <label>Chọn các buổi cần AI tự động học (chỉ chạy buổi được tick):</label>
        <div class="skip-tools">
          <button type="button" class="btn-mini" onclick="selectTheory()">Chọn các buổi lý thuyết</button>
          <button type="button" class="btn-mini" onclick="clearSkips()">Bỏ chọn tất cả</button>
        </div>
      </div>
      <div id="skipGrid" class="skip-grid"></div>
    </div>

    <div class="card actions">
      <button id="btnLogin" class="main-btn btn-secondary" onclick="startLogin()">1. Mở Chrome đăng nhập</button>
      <button id="btnRun" class="main-btn btn-primary" onclick="startRun()">2. Bắt đầu chạy</button>
      <button id="btnStop" class="main-btn btn-danger" onclick="stopWorker()" disabled>Dừng</button>
      <span id="statusPill" class="status-pill">Sẵn sàng</span>
    </div>

    <div class="card">
      <label style="display:block; margin-bottom: 8px;">Nhật ký hoạt động</label>
      <div id="logBox" class="log-box"></div>
    </div>
  </div>

  <script>
    document.getElementById("model").value = "__DEFAULT_MODEL__";

    const THEORY_SESSIONS = new Set([1, 3, 5, 7, 11, 13, 15, 17, 19]);
    const skipGrid = document.getElementById("skipGrid");

    for (let i = 1; i <= 25; i++) {
      const label = document.createElement("label");
      label.className = "skip-item";
      label.innerHTML = `<input type="checkbox" value="${i}" /> <span>Buổi ${i}</span>`;
      const cb = label.querySelector("input");
      cb.addEventListener("change", () => {
        label.classList.toggle("checked", cb.checked);
      });
      skipGrid.appendChild(label);
    }

    function setSkipValues(set) {
      skipGrid.querySelectorAll("input[type='checkbox']").forEach((cb) => {
        cb.checked = set.has(Number(cb.value));
        cb.parentElement.classList.toggle("checked", cb.checked);
      });
    }

    function selectTheory() { setSkipValues(THEORY_SESSIONS); }
    function clearSkips() { setSkipValues(new Set()); }

    function getSkipList() {
      return Array.from(skipGrid.querySelectorAll("input:checked")).map((cb) => Number(cb.value));
    }

    async function postJson(path, body = {}) {
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      return res.json();
    }

    function startLogin() {
      postJson("/api/login", { url: document.getElementById("url").value });
    }

    function startRun() {
      postJson("/api/run", {
        url: document.getElementById("url").value,
        lesson: document.getElementById("lesson").value,
        model: document.getElementById("model").value,
        headless: document.getElementById("headless").checked,
        use_existing: document.getElementById("useExisting").checked,
        skip_sessions: getSkipList(),
      });
    }

    function stopWorker() {
      postJson("/api/stop");
    }

    async function pollStatus() {
      try {
        const res = await fetch("/api/status");
        const data = await res.json();
        document.getElementById("statusPill").textContent = data.status;
        document.getElementById("btnLogin").disabled = data.running;
        document.getElementById("btnRun").disabled = data.running;
        document.getElementById("btnStop").disabled = !data.running;

        const logBox = document.getElementById("logBox");
        const text = data.logs.join("\\n");
        if (logBox.textContent !== text) {
          logBox.textContent = text;
          logBox.scrollTop = logBox.scrollHeight;
        }
      } catch (e) {}
      setTimeout(pollStatus, 400);
    }

    pollStatus();
  </script>
</body>
</html>
"""


class AppState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.status = "Sẵn sàng"
        self.logs: list[str] = []
        self.stop_event = threading.Event()

    def add_log(self, msg: str) -> None:
        with self.lock:
            self.logs.append(msg)
            if len(self.logs) > 300:
                self.logs = self.logs[-300:]

    def set_state(self, running: bool, status: str) -> None:
        with self.lock:
            self.running = running
            self.status = status

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "running": self.running,
                "status": self.status,
                "logs": list(self.logs),
            }


STATE = AppState()


def _launch_login(url: str) -> None:
    if STATE.running:
        return
    STATE.stop_event.clear()
    STATE.set_state(True, "Đang mở Chrome đăng nhập...")

    def _worker() -> None:
        try:
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=CONFIG.user_data_dir,
                    headless=False,
                )
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(url, wait_until="domcontentloaded")
                STATE.add_log(
                    "Chrome đã mở. Đăng nhập xong hãy bấm 'Dừng' (hoặc đóng tab) để lưu session."
                )
                while not STATE.stop_event.is_set() and len(context.pages) > 0:
                    page.wait_for_timeout(500)
                context.close()
                STATE.add_log("Đã lưu phiên đăng nhập vào browser_profile/.")
        except Exception as exc:
            STATE.add_log(f"Lỗi: {exc}")
        finally:
            STATE.set_state(False, "Sẵn sàng")

    threading.Thread(target=_worker, daemon=True).start()


def _get_chrome_cdp_url() -> str | None:
    port_file = os.path.expanduser(
        "~/Library/Application Support/Google/Chrome/DevToolsActivePort"
    )
    if os.path.exists(port_file):
        with open(port_file, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.read().splitlines() if line.strip()]
        if lines and lines[0].isdigit():
            port = lines[0]
            if len(lines) >= 2 and lines[1].startswith("/"):
                return f"ws://127.0.0.1:{port}{lines[1]}"
            return f"http://127.0.0.1:{port}"
    return None


def _launch_lesson(
    url: str,
    lesson: str,
    model: str,
    headless: bool,
    use_existing: bool,
    skip_sessions: list[int],
) -> None:
    if STATE.running:
        return
    STATE.stop_event.clear()
    STATE.set_state(True, "Đang chạy...")

    def _worker() -> None:
        try:
            ai = AIHelper(model=model)
            with sync_playwright() as p:
                cdp_url = _get_chrome_cdp_url() if use_existing else None
                browser = None
                if cdp_url:
                    STATE.add_log(f"Đang kết nối vào Chrome đang mở ({cdp_url})...")
                    browser = p.chromium.connect_over_cdp(cdp_url)
                    context = browser.contexts[0]
                    # Ưu tiên dùng lại tab LMS đang mở sẵn nếu có
                    lms_pages = [
                        pg for pg in context.pages if "lms-student.rikkei.edu.vn" in pg.url
                    ]
                    if lms_pages:
                        page = lms_pages[0]
                        page.bring_to_front()
                        if url and url not in page.url:
                            page.goto(url, wait_until="domcontentloaded")
                    else:
                        page = context.new_page()
                        page.goto(url, wait_until="domcontentloaded")
                else:
                    context = p.chromium.launch_persistent_context(
                        user_data_dir=CONFIG.user_data_dir,
                        headless=headless,
                    )
                    page = context.pages[0] if context.pages else context.new_page()
                    STATE.add_log(f"Đang mở URL: {url}")
                    page.goto(url, wait_until="domcontentloaded")

                if lesson:
                    open_sidebar = page.locator(SELECTORS.sidebar_open_btn).first
                    if open_sidebar.count() > 0 and open_sidebar.is_visible():
                        open_sidebar.click()

                    lesson_btn = page.get_by_text(lesson, exact=False).first
                    if lesson_btn.count() > 0 and lesson_btn.is_visible():
                        STATE.add_log(f"Đang chọn bài học: {lesson}")
                        lesson_btn.click()

                    run_video_with_popups(
                        page, ai, log=STATE.add_log, stop_event=STATE.stop_event
                    )
                    lesson_context = run_reading_and_short_answers(
                        page, ai, log=STATE.add_log, stop_event=STATE.stop_event
                    )
                    run_final_mcqs(
                        page,
                        ai,
                        lesson_context,
                        log=STATE.add_log,
                        stop_event=STATE.stop_event,
                    )
                    STATE.add_log("Hoàn tất Lesson!")
                else:
                    run_selected_sessions(
                        page,
                        ai,
                        target_sessions=set(skip_sessions),
                        target_url=url,
                        log=STATE.add_log,
                        stop_event=STATE.stop_event,
                    )
                    STATE.add_log("Hoàn tất các buổi đã chọn!")

                if browser is not None:
                    browser.close()  # Chỉ ngắt kết nối CDP, không tắt Chrome của bạn
                else:
                    context.close()
        except InterruptedError as exc:
            STATE.add_log(str(exc))
        except Exception as exc:
            STATE.add_log(f"Lỗi: {exc}")
        finally:
            STATE.set_state(False, "Sẵn sàng")

    threading.Thread(target=_worker, daemon=True).start()


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/api/status":
            self._send_json(STATE.snapshot())
            return

        html = (
            HTML_PAGE.replace("__DEFAULT_URL__", CONFIG.lms_url)
            .replace("__DEFAULT_LESSON__", SELECTORS.lesson_item_text)
            .replace("__DEFAULT_MODEL__", CONFIG.gemini_model)
            .replace("__DEFAULT_HEADLESS__", "checked" if CONFIG.headless else "")
        ).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

        if self.path == "/api/login":
            _launch_login(body.get("url", CONFIG.lms_url).strip())
            self._send_json({"ok": True})
        elif self.path == "/api/run":
            _launch_lesson(
                url=body.get("url", CONFIG.lms_url).strip(),
                lesson=body.get("lesson", "").strip(),
                model=body.get("model", CONFIG.gemini_model).strip(),
                headless=bool(body.get("headless", False)),
                use_existing=bool(body.get("use_existing", True)),
                skip_sessions=[int(x) for x in body.get("skip_sessions", [])],
            )
            self._send_json({"ok": True})
        elif self.path == "/api/stop":
            STATE.stop_event.set()
            STATE.add_log("Đang gửi tín hiệu dừng...")
            STATE.set_state(True, "Đang dừng...")
            self._send_json({"ok": True})
        else:
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def _open_app_window(url: str) -> None:
    chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if os.path.exists(chrome_bin):
        subprocess.Popen(
            [chrome_bin, f"--app={url}", "--window-size=840,760"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        webbrowser.open(url)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), RequestHandler)
    url = f"http://{HOST}:{PORT}"
    print(f"Giao diện đang chạy tại: {url} (Nhấn Ctrl+C để thoát)")
    threading.Timer(0.4, _open_app_window, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã đóng giao diện.")
        server.server_close()


if __name__ == "__main__":
    main()
