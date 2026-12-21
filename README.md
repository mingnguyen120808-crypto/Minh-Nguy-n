# Vietsub Studio

Ứng dụng desktop Python (`PySide6`) làm phụ đề, dịch AI, lồng tiếng Việt, che phụ đề gốc/logo và render MP4 — tối ưu cho **Windows + CPU + Intel Iris Xe Graphics**.

## Chạy ứng dụng
- Double-click file `run_app.bat`
- Hoặc mở PowerShell tại thư mục này:
  ```powershell
  .\.venv\Scripts\python.exe main.py
  ```

## Cấu trúc dự án
- `main.py` — Giao diện chính `PySide6` (đầy đủ 7 tab kết nối worker chạy nền không treo UI)
- `core/config.py` — Nạp `PATH` Windows (FFmpeg/Git/VS Code), lưu/đọc cấu hình (`%LOCALAPPDATA%\VietsubStudio\settings.json`)
- `core/media.py` — `ffprobe`, OpenCV frame reader, tải video `yt-dlp`, nối clip & cắt đoạn `ffmpeg`
- `core/ocr_whisper.py` — `RapidOCR` tự dò vùng sub + trích phụ đề cứng ra SRT, `Faster-Whisper` CPU `int8`
- `core/translate.py` — Đọc/ghi SRT, dịch theo lô bằng **Google Gemini / OpenAI / OpenRouter / Grok** (xoay vòng nhiều API key, quy tắc xưng hô)
- `core/tts.py` — Lồng tiếng Việt bằng `edge-tts` (`Hoài My` / `Nam Minh`), cắt khoảng lặng & căn tốc độ theo SRT
- `core/render.py` — Render MP4 bằng `ffmpeg` (`-filter_complex_script`): làm mờ phụ đề gốc, che logo cố định, chèn logo kênh PNG, burn-in sub Việt, trộn nhạc nền, ưu tiên `h264_qsv` fallback `libx264`
- `core/pipeline.py` — Quy trình tự động 7 bước (`AutoPipelineWorker`) & worker đa năng (`FuncWorker`)
- `widgets/region_canvas.py` — Khung xem trước video kéo-thả vùng che phụ đề gốc (cam) và vùng logo cố định (vàng)
- `widgets/pipeline_dialog.py` — Cửa sổ theo dõi tiến độ 7 bước trực tiếp

## Cài lại môi trường
```powershell
.\setup_env.ps1
```
