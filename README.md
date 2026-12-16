# LMS AI Auto-Learner (Tool nội bộ)

Tool tự động hóa quy trình học một Lesson (Video + Popup Quiz -> Bài đọc + 3 câu hỏi -> 5 câu trắc nghiệm) bằng **Python + Playwright + Gemini API**.

## 1. Cấu hình
Tạo file `.env` từ `.env.example` và điền thông tin thật:

```bash
cp .env.example .env
```

- `GEMINI_API_KEY`: API key của Google Gemini.
- `LMS_URL`: Đường dẫn trang học tập của bạn.

Chỉnh sửa các CSS selector trong `config.py` (`SELECTORS`) cho khớp với HTML thực tế trên trang web của bạn.

## 2. Lưu phiên đăng nhập lần đầu
```bash
.venv/bin/python main.py --login-only
```
Đăng nhập thủ công trên trình duyệt vừa mở, sau đó quay lại terminal nhấn `Enter` để lưu session vào `browser_profile/`.

## 3. Chạy tự động Lesson
### Cách 1: Mở giao diện cửa sổ (khuyên dùng)
```bash
.venv/bin/python gui.py
```

### Cách 2: Chạy bằng dòng lệnh
```bash
.venv/bin/python main.py --lesson "Lesson 01 - Vai trò mới của lập trình viên"
```
