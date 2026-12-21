"""Trích phụ đề cứng (RapidOCR) & nhận diện lời thoại (Faster-Whisper CPU int8)."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from core.media import extract_audio_wav, probe_video
from core.translate import SrtItem

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[float, str], None]]
CancelFn = Optional[Callable[[], bool]]

_OCR_ENGINE = None


def get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _norm_rect_to_px(norm_rect: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    nx, ny, nw, nh = norm_rect
    x1 = max(0, min(w - 2, int(round(nx * w))))
    y1 = max(0, min(h - 2, int(round(ny * h))))
    rw = max(2, min(w - x1, int(round(nw * w))))
    rh = max(2, min(h - y1, int(round(nh * h))))
    return x1, y1, rw, rh


def _text_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.strip(), b.strip()).ratio()


def ocr_frame_text(frame_rgb: np.ndarray, norm_rect: Optional[list[float]] = None) -> tuple[str, list[tuple[int, int, int, int]]]:
    """Chạy RapidOCR trên 1 frame (hoặc 1 vùng cắt). Trả về (text, list_boxes_in_full_frame)."""
    h, w = frame_rgb.shape[:2]
    ox, oy = 0, 0
    if norm_rect:
        ox, oy, rw, rh = _norm_rect_to_px(norm_rect, w, h)
        crop = frame_rgb[oy : oy + rh, ox : ox + rw]
    else:
        crop = frame_rgb
    if crop.size == 0:
        return "", []

    engine = get_ocr_engine()
    bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
    result, _ = engine(bgr)
    if not result:
        return "", []

    lines: list[tuple[float, str]] = []
    boxes: list[tuple[int, int, int, int]] = []
    for entry in result:
        pts, txt, score = entry
        if float(score) < 0.45:
            continue
        t = str(txt).strip()
        if not t:
            continue
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        bx1 = int(round(min(xs))) + ox
        by1 = int(round(min(ys))) + oy
        bx2 = int(round(max(xs))) + ox
        by2 = int(round(max(ys))) + oy
        lines.append((min(ys), t))
        boxes.append((bx1, by1, bx2 - bx1, by2 - by1))

    lines.sort(key=lambda item: item[0])
    return " ".join(t for _, t in lines).strip(), boxes


def detect_subtitle_region(
    video_path: str | Path,
    sample_count: int = 12,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
) -> tuple[list[float], int]:
    """Lấy mẫu sample_count khung hình ở nửa dưới video để tự tìm vùng phụ đề cứng."""
    info = probe_video(video_path)
    if info.duration <= 0 or info.width <= 0 or info.height <= 0:
        return [0.10, 0.80, 0.80, 0.13], 0

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [0.10, 0.80, 0.80, 0.13], 0

    search_rect = [0.04, 0.55, 0.92, 0.42]
    all_boxes: list[tuple[int, int, int, int]] = []
    hits = 0
    try:
        times = np.linspace(info.duration * 0.08, info.duration * 0.92, max(1, sample_count))
        for idx, t in enumerate(times, start=1):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
            ok, bgr = cap.read()
            if ok and bgr is not None:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                txt, boxes = ocr_frame_text(rgb, search_rect)
                if txt and boxes:
                    hits += 1
                    all_boxes.extend(boxes)
            if progress_cb:
                progress_cb(idx / len(times) * 100.0, f"Quét mẫu {idx}/{len(times)}")
    finally:
        cap.release()

    if not all_boxes:
        if log_cb:
            log_cb("WARN: Không tự phát hiện được vùng chữ mẫu, dùng vùng mặc định phía dưới.")
        return [0.10, 0.80, 0.80, 0.13], 0

    # Use percentile bounds to avoid outlier watermarks
    xs1 = np.array([b[0] for b in all_boxes], dtype=float)
    ys1 = np.array([b[1] for b in all_boxes], dtype=float)
    xs2 = np.array([b[0] + b[2] for b in all_boxes], dtype=float)
    ys2 = np.array([b[1] + b[3] for b in all_boxes], dtype=float)

    pad_x = info.width * 0.03
    pad_y = info.height * 0.015
    x1 = max(0.0, float(np.percentile(xs1, 10)) - pad_x)
    y1 = max(0.0, float(np.percentile(ys1, 15)) - pad_y)
    x2 = min(float(info.width), float(np.percentile(xs2, 90)) + pad_x)
    y2 = min(float(info.height), float(np.percentile(ys2, 85)) + pad_y)

    # Ensure sensible minimum box size
    if x2 - x1 < info.width * 0.25:
        cx = (x1 + x2) / 2.0
        x1 = max(0.0, cx - info.width * 0.25)
        x2 = min(float(info.width), cx + info.width * 0.25)
    if y2 - y1 < info.height * 0.06:
        cy = (y1 + y2) / 2.0
        y1 = max(0.0, cy - info.height * 0.04)
        y2 = min(float(info.height), cy + info.height * 0.04)

    norm = [
        round(x1 / info.width, 4),
        round(y1 / info.height, 4),
        round((x2 - x1) / info.width, 4),
        round((y2 - y1) / info.height, 4),
    ]
    if log_cb:
        log_cb(f"INFO: Tự tìm vùng phụ đề thành công ({hits}/{sample_count} khung hình có chữ).")
    return norm, hits


def ocr_video_to_srt(
    video_path: str | Path,
    norm_rect: list[float],
    sample_fps: float = 1.0,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> list[SrtItem]:
    """Quét phụ đề cứng trong vùng norm_rect và gom thành danh sách SrtItem."""
    info = probe_video(video_path)
    duration = max(info.duration, 0.1)
    step_sec = 1.0 / max(0.25, min(4.0, float(sample_fps)))

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được video: {video_path}")

    raw_segments: list[tuple[float, float, str]] = []
    cur_text = ""
    cur_start = 0.0
    cur_end = 0.0

    timestamps = np.arange(0.0, duration, step_sec)
    total = max(1, len(timestamps))
    if log_cb:
        log_cb(f"INFO: Bắt đầu OCR {total} khung hình ({sample_fps:.1f} fps) bằng RapidOCR...")

    try:
        for i, t in enumerate(timestamps):
            if cancel_cb and cancel_cb():
                raise RuntimeError("Đã hủy trích phụ đề OCR.")
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            txt, _ = ocr_frame_text(rgb, norm_rect)

            if txt:
                if cur_text and _text_similarity(cur_text, txt) >= 0.72:
                    cur_end = float(t) + step_sec
                    if len(txt) > len(cur_text):
                        cur_text = txt
                else:
                    if cur_text:
                        raw_segments.append((cur_start, min(cur_end, duration), cur_text))
                    cur_text = txt
                    cur_start = float(t)
                    cur_end = float(t) + step_sec
            else:
                if cur_text:
                    raw_segments.append((cur_start, min(cur_end, duration), cur_text))
                    cur_text = ""

            if progress_cb and (i % 2 == 0 or i == total - 1):
                progress_cb((i + 1) / total * 100.0, f"OCR {i + 1}/{total} khung ({len(raw_segments)} câu)")

        if cur_text:
            raw_segments.append((cur_start, min(cur_end, duration), cur_text))
    finally:
        cap.release()

    items: list[SrtItem] = []
    for idx, (s, e, text) in enumerate(raw_segments, start=1):
        if e - s < 0.2:
            e = min(duration, s + 0.5)
        items.append(SrtItem(index=idx, start=s, end=e, text=text))

    if log_cb:
        log_cb(f"INFO: OCR hoàn tất — trích được {len(items)} dòng phụ đề.")
    return items


def whisper_video_to_srt(
    video_path: str | Path,
    work_dir: str | Path,
    model_size: str = "base",
    language: Optional[str] = None,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> list[SrtItem]:
    """Nhận diện lời thoại bằng Faster-Whisper (CPU int8, tối ưu máy không GPU NVIDIA)."""
    from faster_whisper import WhisperModel

    info = probe_video(video_path)
    duration = max(info.duration, 0.1)
    wav_path = Path(work_dir) / "whisper_input.wav"
    if log_cb:
        log_cb("INFO: Đang tách âm thanh WAV 16kHz để nhận diện Whisper...")
    extract_audio_wav(video_path, wav_path, sample_rate=16000)

    if log_cb:
        log_cb(f"INFO: Đang nạp model Whisper '{model_size}' (CPU int8, lần đầu sẽ tải model)...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")

    lang = None if (not language or language == "auto") else language
    segments, _ = model.transcribe(str(wav_path), language=lang, vad_filter=True)

    items: list[SrtItem] = []
    for seg in segments:
        if cancel_cb and cancel_cb():
            raise RuntimeError("Đã hủy nhận diện Whisper.")
        text = str(seg.text or "").strip()
        if not text:
            continue
        items.append(SrtItem(index=len(items) + 1, start=float(seg.start), end=float(seg.end), text=text))
        if progress_cb:
            pct = min(99.0, float(seg.end) / duration * 100.0)
            progress_cb(pct, f"Whisper {len(items)} câu ({pct:.0f}%)")

    if progress_cb:
        progress_cb(100.0, f"Hoàn tất {len(items)} câu")
    if log_cb:
        log_cb(f"INFO: Whisper hoàn tất — nhận diện {len(items)} câu.")
    return items


def merge_whisper_and_ocr(whisper_items: list[SrtItem], ocr_items: list[SrtItem]) -> list[SrtItem]:
    """Giữ câu của Whisper làm chính, bổ sung câu OCR ở các khoảng trống chưa có lời thoại."""
    if not whisper_items:
        return list(ocr_items)
    if not ocr_items:
        return list(whisper_items)

    merged = list(whisper_items)
    for ocr_it in ocr_items:
        mid = (ocr_it.start + ocr_it.end) / 2.0
        overlaps = any(w.start - 0.3 <= mid <= w.end + 0.3 for w in whisper_items)
        if not overlaps:
            merged.append(ocr_it)

    merged.sort(key=lambda x: x.start)
    for i, it in enumerate(merged, start=1):
        it.index = i
    return merged
