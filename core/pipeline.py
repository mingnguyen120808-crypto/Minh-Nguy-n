"""Quy trình tự động 7 bước (QThread worker) cho Vietsub Studio."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal

from core.config import get_api_key, safe_filename
from core.media import download_video, probe_video
from core.ocr_whisper import (
    detect_subtitle_region,
    merge_whisper_and_ocr,
    ocr_video_to_srt,
    whisper_video_to_srt,
)
from core.render import render_video
from core.translate import SrtItem, translate_srt_items, write_srt
from core.tts import build_voice_track

STEP_NAMES = [
    "01  Tải video",
    "02  Tìm vị trí phụ đề",
    "03  Trích phụ đề",
    "04  Dịch phụ đề",
    "05  Tạo âm thanh",
    "06  Ghép âm thanh",
    "07  Render video",
]


class AutoPipelineWorker(QThread):
    """Chạy tự động 7 bước cho 1 video nguồn (đường dẫn local hoặc URL)."""

    # (step_index 0..6, status_text, pct 0..100, elapsed_str)
    step_updated = Signal(int, str, float, str)
    overall_updated = Signal(str, float)  # (status_text, overall_pct 0..100)
    log_emitted = Signal(str)
    video_ready = Signal(str, list)  # (local_video_path, detected_sub_region)
    finished_ok = Signal(str)  # output_mp4_path
    failed = Signal(str)  # error_msg

    def __init__(self, source: str, settings: dict, parent=None) -> None:
        super().__init__(parent)
        self.source = source.strip()
        self.settings = settings
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def _is_cancelled(self) -> bool:
        return self._cancel.is_set()

    @staticmethod
    def _fmt_elapsed(sec: float) -> str:
        s = max(0, int(sec))
        m, r = divmod(s, 60)
        return f"{m:02d}:{r:02d}"

    def _log(self, msg: str) -> None:
        self.log_emitted.emit(msg)

    def _set_step(self, idx: int, status: str, pct: float, start_t: float) -> None:
        self.step_updated.emit(idx, status, pct, self._fmt_elapsed(time.monotonic() - start_t))
        overall = (idx + pct / 100.0) / 7.0 * 100.0
        self.overall_updated.emit(STEP_NAMES[idx], min(100.0, overall))

    def run(self) -> None:
        try:
            work_root = Path(self.settings.get("work_dir", str(Path.home() / "Documents" / "Vietsub Studio" / "_du_lieu")))
            out_root = Path(self.settings.get("output_dir", str(Path.home() / "Documents" / "Vietsub Studio" / "Thanh pham")))
            work_root.mkdir(parents=True, exist_ok=True)
            out_root.mkdir(parents=True, exist_ok=True)

            # ---- STEP 0: Download / Locate Video ----
            t0 = time.monotonic()
            self._set_step(0, "Đang chạy", 5.0, t0)
            is_url = self.source.lower().startswith(("http://", "https://"))
            if is_url:
                local_video = download_video(
                    self.source,
                    work_root / "downloads",
                    progress_cb=lambda p, m: self._set_step(0, m, p, t0),
                    log_cb=self._log,
                    cancel_cb=self._is_cancelled,
                )
                self._set_step(0, "Hoàn tất", 100.0, t0)
            else:
                local_video = Path(self.source)
                if not local_video.exists():
                    raise FileNotFoundError(f"Không tìm thấy video: {self.source}")
                self._set_step(0, "Đã có video", 100.0, t0)

            job_name = safe_filename(local_video.stem)
            job_dir = work_root / "jobs" / job_name
            job_dir.mkdir(parents=True, exist_ok=True)
            info = probe_video(local_video)
            self._log(f"INFO: Video {local_video.name} · {info.width}×{info.height} · {info.duration:.1f}s")

            # ---- STEP 1: Detect Subtitle Region ----
            t1 = time.monotonic()
            mode = str(self.settings.get("ocr_mode", "ocr"))
            sub_region = list(self.settings.get("sub_region", [0.10, 0.80, 0.80, 0.13]))
            if mode in ("ocr", "whisper_ocr"):
                self._set_step(1, "Đang tìm", 10.0, t1)
                detected, hits = detect_subtitle_region(
                    local_video,
                    sample_count=10,
                    progress_cb=lambda p, m: self._set_step(1, m, p, t1),
                    log_cb=self._log,
                )
                if hits > 0:
                    sub_region = detected
                self._set_step(1, "Hoàn tất" if hits > 0 else "Dùng vùng sẵn", 100.0, t1)
            else:
                self._set_step(1, "Bỏ qua (Whisper)", 100.0, t1)
            self.video_ready.emit(str(local_video), sub_region)

            if self._is_cancelled():
                raise RuntimeError("Đã hủy quy trình.")

            # ---- STEP 2: Extract Subtitle (OCR / Whisper / Both) ----
            t2 = time.monotonic()
            self._set_step(2, "Đang chạy", 5.0, t2)
            src_lang = str(self.settings.get("source_lang", "zh"))
            ocr_fps = float(self.settings.get("ocr_fps", 1.0))
            whisper_model = str(self.settings.get("whisper_model", "base"))

            src_items: list[SrtItem] = []
            if mode == "ocr":
                src_items = ocr_video_to_srt(
                    local_video, sub_region, sample_fps=ocr_fps,
                    progress_cb=lambda p, m: self._set_step(2, m, p, t2),
                    log_cb=self._log, cancel_cb=self._is_cancelled,
                )
            elif mode == "whisper":
                src_items = whisper_video_to_srt(
                    local_video, job_dir, model_size=whisper_model, language=src_lang,
                    progress_cb=lambda p, m: self._set_step(2, m, p, t2),
                    log_cb=self._log, cancel_cb=self._is_cancelled,
                )
            else:
                w_items = whisper_video_to_srt(
                    local_video, job_dir, model_size=whisper_model, language=src_lang,
                    progress_cb=lambda p, m: self._set_step(2, m, p * 0.55, t2),
                    log_cb=self._log, cancel_cb=self._is_cancelled,
                )
                o_items = ocr_video_to_srt(
                    local_video, sub_region, sample_fps=ocr_fps,
                    progress_cb=lambda p, m: self._set_step(2, m, 55.0 + p * 0.45, t2),
                    log_cb=self._log, cancel_cb=self._is_cancelled,
                )
                src_items = merge_whisper_and_ocr(w_items, o_items)

            src_srt = job_dir / "source.srt"
            write_srt(src_items, src_srt)
            self._set_step(2, f"Hoàn tất ({len(src_items)} câu)", 100.0, t2)

            # ---- STEP 3: Translate ----
            t3 = time.monotonic()
            vi_items = src_items
            if src_items and get_api_key(self.settings):
                self._set_step(3, "Đang dịch", 10.0, t3)
                vi_items = translate_srt_items(
                    src_items, self.settings,
                    progress_cb=lambda p, m: self._set_step(3, m, p, t3),
                    log_cb=self._log, cancel_cb=self._is_cancelled,
                )
                self._set_step(3, "Hoàn tất", 100.0, t3)
            elif not src_items:
                self._set_step(3, "Không có câu", 100.0, t3)
            else:
                self._log("WARN: Chưa nhập API key -> giữ nguyên phụ đề gốc để tiếp tục render.")
                self._set_step(3, "Giữ gốc (chưa có key)", 100.0, t3)

            vi_srt = job_dir / "vi.srt"
            write_srt(vi_items, vi_srt)

            # ---- STEP 4 & 5: TTS Audio & Mix ----
            t4 = time.monotonic()
            voice_track: Optional[Path] = None
            if self.settings.get("tts_enabled", True) and vi_items:
                self._set_step(4, "Đang tạo giọng", 5.0, t4)
                voice_track = build_voice_track(
                    vi_items,
                    total_duration_sec=info.duration,
                    out_dir=job_dir,
                    voice=str(self.settings.get("tts_voice", "vi-VN-HoaiMyNeural")),
                    speed=float(self.settings.get("tts_speed", 1.0)),
                    trim_silence=bool(self.settings.get("tts_trim_silence", True)),
                    align_to_srt=True,
                    progress_cb=lambda p, m: self._set_step(4, m, p, t4),
                    log_cb=self._log,
                    cancel_cb=self._is_cancelled,
                )
                self._set_step(4, "Hoàn tất", 100.0, t4)
                t5 = time.monotonic()
                self._set_step(5, "Sẵn sàng ghép", 100.0, t5)
            else:
                self._set_step(4, "Bỏ qua TTS", 100.0, t4)
                self._set_step(5, "Giữ audio gốc", 100.0, t4)

            # ---- STEP 6: Render MP4 ----
            t6 = time.monotonic()
            self._set_step(6, "Đang render", 5.0, t6)
            render_cfg = dict(self.settings)
            render_cfg["sub_region"] = sub_region
            out_mp4 = out_root / f"{job_name}_vietsub.mp4"
            render_video(
                input_video=local_video,
                output_video=out_mp4,
                settings=render_cfg,
                srt_items=vi_items,
                voice_track=voice_track,
                progress_cb=lambda p, m: self._set_step(6, m, p, t6),
                log_cb=self._log,
                cancel_cb=self._is_cancelled,
            )
            self._set_step(6, "Hoàn tất", 100.0, t6)
            self.overall_updated.emit("Hoàn tất toàn bộ 7 bước", 100.0)
            self.finished_ok.emit(str(out_mp4))
        except Exception as exc:
            self._log(f"ERROR: {exc}")
            self.failed.emit(str(exc))


class FuncWorker(QThread):
    """Worker đa năng để chạy bất kỳ tác vụ nặng nào (tải video, nối clip, OCR, Whisper, dịch, TTS, render) không treo UI."""

    progress = Signal(float, str)
    log = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        try:
            result = self._fn(
                lambda p, m="": self.progress.emit(float(p), str(m)),
                lambda msg: self.log.emit(str(msg)),
                self.is_cancelled,
            )
            self.done.emit(result)
        except Exception as exc:
            self.log.emit(f"ERROR: {exc}")
            self.failed.emit(str(exc))
