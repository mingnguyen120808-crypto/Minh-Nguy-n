"""Tạo giọng đọc tiếng Việt bằng Edge-TTS, cắt khoảng lặng & ghép track đồng bộ SRT."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Callable, Optional

from pydub import AudioSegment
from pydub.silence import detect_nonsilent

from core.config import which_ffmpeg
from core.translate import SrtItem

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[float, str], None]]
CancelFn = Optional[Callable[[], bool]]

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VI_VOICES = [
    ("vi-VN-HoaiMyNeural", "Hoài My (Nữ · Edge-TTS)"),
    ("vi-VN-NamMinhNeural", "Nam Minh (Nam · Edge-TTS)"),
]


def _speed_to_rate_str(speed: float) -> str:
    pct = int(round((float(speed) - 1.0) * 100.0))
    pct = max(-50, min(100, pct))
    return f"{pct:+d}%"


async def _tts_save_async(text: str, voice: str, rate: str, out_mp3: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await comm.save(str(out_mp3))


def synthesize_line(text: str, voice: str, speed: float, out_mp3: str | Path) -> Path:
    p = Path(out_mp3)
    p.parent.mkdir(parents=True, exist_ok=True)
    rate_str = _speed_to_rate_str(speed)
    asyncio.run(_tts_save_async(text.strip(), voice, rate_str, p))
    return p


def _configure_pydub_ffmpeg() -> None:
    ffmpeg = which_ffmpeg()
    if ffmpeg:
        AudioSegment.converter = ffmpeg
        AudioSegment.ffmpeg = ffmpeg


def _trim_silence(seg: AudioSegment, silence_thresh: int = -42, min_pad_ms: int = 60) -> AudioSegment:
    ranges = detect_nonsilent(seg, min_silence_len=120, silence_thresh=silence_thresh)
    if not ranges:
        return seg
    start_ms = max(0, ranges[0][0] - min_pad_ms)
    end_ms = min(len(seg), ranges[-1][1] + min_pad_ms)
    return seg[start_ms:end_ms]


def _time_stretch_ffmpeg(src: Path, dst: Path, speed_factor: float) -> Path:
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        return src
    # Clamp atempo chain within [0.5, 2.0] per stage
    factor = max(0.5, min(2.0, speed_factor))
    cmd = [
        ffmpeg, "-y", "-i", str(src),
        "-filter:a", f"atempo={factor:.3f}",
        "-vn", str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if res.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
        return dst
    return src


def build_voice_track(
    items: list[SrtItem],
    total_duration_sec: float,
    out_dir: str | Path,
    voice: str = "vi-VN-HoaiMyNeural",
    speed: float = 1.0,
    trim_silence: bool = True,
    align_to_srt: bool = True,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> Path:
    """Sinh MP3 từng câu bằng Edge-TTS và ghép thành 1 file track WAV/MP3 khớp mốc SRT."""
    _configure_pydub_ffmpeg()
    out_folder = Path(out_dir)
    lines_dir = out_folder / "tts_lines"
    lines_dir.mkdir(parents=True, exist_ok=True)

    total_ms = max(1000, int(round(total_duration_sec * 1000.0)))
    canvas = AudioSegment.silent(duration=total_ms)

    total = len(items)
    if log_cb:
        log_cb(f"INFO: Bắt đầu tạo giọng đọc {total} câu ({voice}, tốc độ {speed:.2f}x)...")

    for i, item in enumerate(items, start=1):
        if cancel_cb and cancel_cb():
            raise RuntimeError("Đã hủy tạo giọng đọc TTS.")
        text = item.text.strip()
        if not text:
            continue
        raw_mp3 = lines_dir / f"{i:05d}.mp3"
        try:
            synthesize_line(text, voice=voice, speed=speed, out_mp3=raw_mp3)
        except Exception as exc:
            if log_cb:
                log_cb(f"WARN: Bỏ qua câu {i} do lỗi TTS: {exc}")
            continue

        seg = AudioSegment.from_file(str(raw_mp3))
        if trim_silence:
            seg = _trim_silence(seg)

        # Auto speed-up slightly if voice is longer than allocated slot
        if align_to_srt:
            slot_ms = max(400, int(round((item.end - item.start) * 1000.0)))
            next_start_ms = int(round(items[i].start * 1000.0)) if i < total else total_ms
            max_ms = max(slot_ms, next_start_ms - int(round(item.start * 1000.0)) - 60)
            if len(seg) > max_ms and max_ms > 300:
                ratio = min(1.45, len(seg) / float(max_ms))
                if ratio > 1.06:
                    stretched_path = lines_dir / f"{i:05d}_fit.wav"
                    seg.export(str(lines_dir / f"{i:05d}_tmp.wav"), format="wav")
                    fitted = _time_stretch_ffmpeg(lines_dir / f"{i:05d}_tmp.wav", stretched_path, ratio)
                    seg = AudioSegment.from_file(str(fitted))

        pos_ms = max(0, int(round(item.start * 1000.0)))
        if pos_ms + len(seg) > len(canvas):
            canvas += AudioSegment.silent(duration=(pos_ms + len(seg) - len(canvas) + 200))
        canvas = canvas.overlay(seg, position=pos_ms)

        if progress_cb:
            progress_cb(i / total * 100.0, f"Tạo giọng {i}/{total} câu")

    merged_path = out_folder / "voice_track.mp3"
    canvas.export(str(merged_path), format="mp3", bitrate="192k")
    if log_cb:
        log_cb(f"INFO: Ghép track giọng đọc hoàn tất -> {merged_path.name}")
    return merged_path
