"""Xử lý video nguồn: metadata FFprobe, frame preview OpenCV, tải yt-dlp, nối & chia clip."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from core.config import which_ffmpeg, which_ffprobe

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[float, str], None]]
CancelFn = Optional[Callable[[], bool]]

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class VideoInfo:
    path: str
    width: int
    height: int
    fps: float
    duration: float
    has_audio: bool
    codec: str = ""


def probe_video(path: str | Path) -> VideoInfo:
    """Đọc kích thước, FPS, thời lượng và audio track của video bằng ffprobe (fallback OpenCV)."""
    p = str(path)
    ffprobe = which_ffprobe()
    if ffprobe:
        try:
            cmd = [
                ffprobe,
                "-v", "error",
                "-show_format",
                "-show_streams",
                "-of", "json",
                p,
            ]
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                creationflags=_NO_WINDOW, check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
                streams = data.get("streams", [])
                v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
                a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                fmt = data.get("format", {})
                if v_stream:
                    w = int(v_stream.get("width") or 0)
                    h = int(v_stream.get("height") or 0)
                    fps_str = v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "25/1"
                    if "/" in fps_str:
                        num, den = fps_str.split("/", 1)
                        fps = float(num) / max(float(den), 1.0)
                    else:
                        fps = float(fps_str)
                    dur = float(fmt.get("duration") or v_stream.get("duration") or 0.0)
                    return VideoInfo(
                        path=p,
                        width=w,
                        height=h,
                        fps=round(fps, 3),
                        duration=max(0.0, dur),
                        has_audio=a_stream is not None,
                        codec=str(v_stream.get("codec_name") or ""),
                    )
        except Exception:
            pass

    # Fallback OpenCV
    cap = cv2.VideoCapture(p)
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được video: {p}")
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        dur = frames / max(fps, 1.0)
        return VideoInfo(path=p, width=w, height=h, fps=round(fps, 3), duration=dur, has_audio=True)
    finally:
        cap.release()


def read_frame_at(path: str | Path, seconds: float) -> Optional[np.ndarray]:
    """Đọc 1 khung hình RGB tại giây bất kỳ bằng OpenCV."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, seconds) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            return None
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        cap.release()


def format_duration(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def download_video(
    url: str,
    out_dir: str | Path,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> Path:
    """Tải video từ Douyin / Bilibili / YouTube bằng yt-dlp."""
    import yt_dlp

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    downloaded_path: list[str] = []

    def _hook(d: dict) -> None:
        if cancel_cb and cancel_cb():
            raise RuntimeError("Đã hủy tải video.")
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = (done / total * 100.0) if total else 0.0
            if progress_cb:
                progress_cb(min(pct, 99.0), f"Đang tải {pct:.0f}%")
        elif status == "finished":
            fn = d.get("filename")
            if fn:
                downloaded_path.append(fn)
            if progress_cb:
                progress_cb(100.0, "Đang ghép luồng...")

    ffmpeg = which_ffmpeg()
    ydl_opts: dict = {
        "outtmpl": str(target_dir / "%(title).80s_%(id)s.%(ext)s"),
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "progress_hooks": [_hook],
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if ffmpeg:
        ydl_opts["ffmpeg_location"] = str(Path(ffmpeg).parent)

    if log_cb:
        log_cb(f"INFO: Đang tải video bằng yt-dlp: {url}")

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        fp = ydl.prepare_filename(info)
        mp4_fp = str(Path(fp).with_suffix(".mp4"))
        if Path(mp4_fp).exists():
            return Path(mp4_fp)
        if Path(fp).exists():
            return Path(fp)

    if downloaded_path and Path(downloaded_path[-1]).exists():
        return Path(downloaded_path[-1])
    raise RuntimeError("Tải video hoàn tất nhưng không tìm thấy file đầu ra.")


def concat_videos(
    paths: list[str | Path],
    output_path: str | Path,
    log_cb: LogFn = None,
) -> Path:
    """Nối nhiều clip MP4 (tự re-encode chuẩn đồng nhất nếu khác codec/resolution)."""
    if not paths:
        raise ValueError("Danh sách clip trống.")
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Chưa tìm thấy FFmpeg.")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    list_file = out.parent / f".concat_{out.stem}.txt"
    try:
        lines = []
        for p in paths:
            escaped = str(Path(p).resolve()).replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        list_file.write_text("\n".join(lines), encoding="utf-8")

        if log_cb:
            log_cb(f"INFO: Đang nối {len(paths)} clip -> {out.name}")

        # Try stream copy first (fast)
        cmd_copy = [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c", "copy", str(out),
        ]
        res = subprocess.run(cmd_copy, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
        if res.returncode == 0 and out.exists() and out.stat().st_size > 0:
            return out

        # Fallback: re-encode to uniform H.264 + AAC
        cmd_re = [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out),
        ]
        res2 = subprocess.run(cmd_re, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
        if res2.returncode != 0:
            raise RuntimeError(f"FFmpeg nối clip thất bại:\n{res2.stderr[-800:]}")
        return out
    finally:
        if list_file.exists():
            try:
                list_file.unlink()
            except Exception:
                pass


def split_video_segment(
    input_path: str | Path,
    output_path: str | Path,
    start_sec: float,
    end_sec: float,
    log_cb: LogFn = None,
) -> Path:
    """Cắt 1 đoạn video từ start_sec đến end_sec."""
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Chưa tìm thấy FFmpeg.")
    if end_sec <= start_sec:
        raise ValueError("Thời gian kết thúc phải lớn hơn thời gian bắt đầu.")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    dur = end_sec - start_sec
    if log_cb:
        log_cb(f"INFO: Cắt video {format_duration(start_sec)} -> {format_duration(end_sec)}")
    cmd = [
        ffmpeg, "-y",
        "-ss", f"{start_sec:.3f}",
        "-i", str(input_path),
        "-t", f"{dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k",
        str(out),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg cắt clip thất bại:\n{res.stderr[-800:]}")
    return out


def extract_audio_wav(input_path: str | Path, output_wav: str | Path, sample_rate: int = 16000) -> Path:
    """Tách âm thanh mono 16kHz WAV để đưa vào Faster-Whisper."""
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Chưa tìm thấy FFmpeg.")
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-i", str(input_path),
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-c:a", "pcm_s16le", str(out),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg tách audio thất bại:\n{res.stderr[-800:]}")
    return out
