# DocuTutor — Web Học Tập AI Bám Sát Tài Liệu Gốc

DocuTutor là ứng dụng web cá nhân (sẵn sàng mở rộng đa người dùng) giúp bạn tải lên tài liệu học tập (`.pdf`, `.docx`, `.pptx`, `.md`, `.txt`, ảnh/PDF scan) và tự động:
1. Trích xuất nội dung kèm tọa độ trang/slide/mục (`[S1]`, `[S2]`, ...), tự động OCR các trang scan bằng Gemini Vision.
2. Phân tích cấu trúc tài liệu và lập **lộ trình bài học theo từng chương/mục**.
3. Giảng giải chi tiết từng bài với **trích dẫn 1-click về đúng đoạn gốc**, tách bạch ví dụ minh họa ngoài tài liệu, kèm bài kiểm tra nhanh và gia sư hỏi đáp trong bài.

## Cài đặt & Chạy nhanh trên Windows

### 1. Tạo môi trường ảo và cài đặt thư viện

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

### 2. Cấu hình Gemini API Key

Bạn có thể tạo file `.env` từ `.env.example`:

```powershell
Copy-Item .env.example .env
```

Sau đó điền `GEMINI_API_KEY=...` vào file `.env`, **hoặc** khởi động web rồi mở mục **Cài đặt** ngay trên giao diện để nhập và kiểm tra API key.

### 3. Khởi chạy ứng dụng

```powershell
.\.venv\Scripts\python.exe run.py
```

Mở trình duyệt tại: `http://127.0.0.1:8000`

## Chạy kiểm thử tự động

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Mở rộng lên Web Đa Người Dùng sau này

Kiến trúc đã tách sẵn:
- **Database (`app/models.py`):** Mọi bảng tài nguyên đều gắn `user_id` liên kết bảng `users`. Chỉ cần đổi `DATABASE_URL` từ SQLite sang `postgresql://...` khi deploy server.
- **Xác thực (`app/auth.py`):** Hiện mặc định `AUTH_MODE=local` trả về tài khoản `local-user`. Khi chuyển sang `AUTH_MODE=jwt`, chỉ cần triển khai xác thực JWT/OAuth trong `get_current_user` mà không phải sửa các router học tập.
- **Lưu trữ file (`app/services/storage.py`):** Đã trừu tượng hóa qua `StorageService`, dễ dàng thay `LocalFileStorage` bằng S3 hoặc Cloudflare R2.
