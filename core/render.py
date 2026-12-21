"""Render MP4 bằng FFmpeg: làm mờ phụ đề gốc, che logo cố định, chèn logo, burn-in sub Việt & mix âm thanh."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional

from core.config import which_ffmpeg
from core.media import probe_video
from core.translate import SrtItem, write_srt

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[float, str], None]]
CancelFn = Optional[Callable[[], bool]]

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")
_QSV_CACHE: Optional[bool] = None


def supports_qsv() -> bool:
    global _QSV_CACHE
    if _QSV_CACHE is not None:
        return _QSV_CACHE
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        _QSV_CACHE = False
        return False
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=_NO_WINDOW,
        )
        _QSV_CACHE = "h264_qsv" in (res.stdout or "")
    except Exception:
        _QSV_CACHE = False
    return _QSV_CACHE


def _norm_to_even_px(rect: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    nx, ny, nw, nh = rect
    x = max(0, min(w - 4, int(round(nx * w))))
    y = max(0, min(h - 4, int(round(ny * h))))
    rw = max(4, min(w - x, int(round(nw * w))))
    rh = max(4, min(h - y, int(round(nh * h))))
    # Keep even dims for yuv420p boxblur stability
    rw = max(4, rw - (rw % 2))
    rh = max(4, rh - (rh % 2))
    return x, y, rw, rh


def _hex_to_ass_bgr(hex_color: str) -> str:
    c = hex_color.strip().lstrip("#")
    if len(c) != 6:
        return "&H00FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H00{b}{g}{r}".upper()


def _srt_enable_expr(srt_items: list[SrtItem], pad: float = 0.2) -> str:
    if not srt_items or len(srt_items) > 80:
        return ""
    parts = [f"between(t,{max(0.0, it.start - pad):.2f},{it.end + pad:.2f})" for it in srt_items]
    return "+".join(parts)


def _clamp_boxblur_radius(strength: int, rw: int, rh: int) -> int:
    max_r = max(1, min(rw, rh) // 4)
    return max(1, min(int(strength), max_r, 30))


def _run_ffmpeg_with_progress(
    cmd: list[str],
    cwd: Path,
    duration: float,
    progress_cb: ProgressFn = None,
    cancel_cb: CancelFn = None,
) -> tuple[int, str]:
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    stderr_lines: list[str] = []
    assert proc.stderr is not None
    try:
        for line in proc.stderr:
            if cancel_cb and cancel_cb():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
                raise RuntimeError("Đã hủy render video.")
            stderr_lines.append(line)
            if len(stderr_lines) > 120:
                stderr_lines.pop(0)
            m = _TIME_RE.search(line)
            if m and progress_cb and duration > 0:
                hh, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
                cur = hh * 3600 + mm * 60 + ss
                pct = max(0.0, min(99.0, cur / duration * 100.0))
                progress_cb(pct, f"Render {pct:.0f}%")
        proc.wait()
        return proc.returncode, "".join(stderr_lines)
    finally:
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()


def render_video(
    input_video: str | Path,
    output_video: str | Path,
    settings: dict,
    srt_items: Optional[list[SrtItem]] = None,
    voice_track: Optional[str | Path] = None,
    max_duration_sec: Optional[float] = None,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> Path:
    """Render MP4 hoàn chỉnh với filter_complex_script (tránh lỗi ký tự/đường dẫn dài trên Windows)."""
    ffmpeg = which_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Chưa tìm thấy FFmpeg.")

    info = probe_video(input_video)
    total_dur = min(info.duration, max_duration_sec) if max_duration_sec else info.duration
    total_dur = max(0.5, total_dur)
    out_path = Path(output_video).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="vs_render_") as tmp_str:
        tmp_dir = Path(tmp_str)
        inputs: list[str] = ["-i", str(Path(input_video).resolve())]
        next_in_idx = 1

        has_voice = bool(voice_track and Path(voice_track).exists())
        voice_idx = None
        if has_voice:
            inputs += ["-i", str(Path(voice_track).resolve())]
            voice_idx = next_in_idx
            next_in_idx += 1

        custom_logo_path = str(settings.get("custom_logo_path", "")).strip()
        use_custom_logo = bool(settings.get("custom_logo_enabled") and custom_logo_path and Path(custom_logo_path).exists())
        logo_idx = None
        if use_custom_logo:
            local_logo = tmp_dir / f"logo{Path(custom_logo_path).suffix or '.png'}"
            shutil.copy2(custom_logo_path, local_logo)
            inputs += ["-i", str(local_logo)]
            logo_idx = next_in_idx
            next_in_idx += 1

        filters: list[str] = []
        v_cur = "[0:v]"
        stage = 0

        # Collect blur regions
        blur_ops: list[tuple[int, int, int, int, int, str]] = []
        if settings.get("sub_blur_enabled", True):
            sx, sy, sw, sh = _norm_to_even_px(settings.get("sub_region", [0.10, 0.80, 0.80, 0.13]), info.width, info.height)
            strength = int(settings.get("sub_blur_strength", 12))
            enable_expr = ""
            if settings.get("sub_blur_mode") == "srt" and srt_items:
                enable_expr = _srt_enable_expr(srt_items, pad=0.2)
            blur_ops.append((sx, sy, sw, sh, strength, enable_expr))

        if settings.get("logo_blur_enabled", False):
            lstrength = int(settings.get("logo_blur_strength", 18))
            for rect in settings.get("logo_blur_regions", []):
                if isinstance(rect, (list, tuple)) and len(rect) == 4:
                    lx, ly, lw, lh = _norm_to_even_px(list(rect), info.width, info.height)
                    blur_ops.append((lx, ly, lw, lh, lstrength, ""))

        for bx, by, bw, bh, bstrength, benable in blur_ops:
            stage += 1
            radius = _clamp_boxblur_radius(bstrength, bw, bh)
            base_lbl = f"[b{stage}base]"
            crop_lbl = f"[b{stage}crop]"
            blur_lbl = f"[b{stage}blur]"
            out_lbl = f"[v{stage}]"
            filters.append(f"{v_cur}split=2{base_lbl}{crop_lbl}")
            filters.append(f"{crop_lbl}crop={bw}:{bh}:{bx}:{by},boxblur={radius}:2{blur_lbl}")
            en = f":enable='{benable}'" if benable else ""
            filters.append(f"{base_lbl}{blur_lbl}overlay={bx}:{by}{en}{out_lbl}")
            v_cur = out_lbl

        # Optional custom logo overlay
        if logo_idx is not None:
            stage += 1
            pos = settings.get("custom_logo_pos", [0.84, 0.04, 0.12])
            nx = float(pos[0]) if len(pos) > 0 else 0.84
            ny = float(pos[1]) if len(pos) > 1 else 0.04
            nw = float(pos[2]) if len(pos) > 2 else 0.12
            lx = max(0, int(round(nx * info.width)))
            ly = max(0, int(round(ny * info.height)))
            lw = max(24, int(round(nw * info.width)))
            logo_lbl = f"[logo{stage}]"
            out_lbl = f"[v{stage}]"
            filters.append(f"[{logo_idx}:v]scale={lw}:-1{logo_lbl}")
            filters.append(f"{v_cur}{logo_lbl}overlay={lx}:{ly}{out_lbl}")
            v_cur = out_lbl

        # Burn-in Vietnamese SRT (using relative filename inside tmp_dir to dodge Windows colon escaping!)
        if settings.get("vi_sub_enabled", True) and srt_items:
            stage += 1
            write_srt(srt_items, tmp_dir / "vi.srt")
            fsize = max(12, int(settings.get("vi_sub_font_size", 24)))
            margin_v = max(4, int(settings.get("vi_sub_margin_v", 28)))
            prim = _hex_to_ass_bgr(str(settings.get("vi_sub_color", "#FFFFFF")))
            outl = _hex_to_ass_bgr(str(settings.get("vi_sub_outline", "#000000")))
            style = (
                f"FontName=Arial,FontSize={fsize},PrimaryColour={prim},"
                f"OutlineColour={outl},BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV={margin_v}"
            )
            out_lbl = f"[v{stage}]"
            filters.append(f"{v_cur}subtitles=vi.srt:charenc=UTF-8:force_style='{style}'{out_lbl}")
            v_cur = out_lbl

        # Ensure output video label
        if v_cur == "[0:v]":
            filters.append("[0:v]null[vout]")
        else:
            filters.append(f"{v_cur}null[vout]")

        # Audio mixing
        orig_vol = max(0.0, float(settings.get("orig_audio_volume", 0.22)))
        tts_vol = max(0.0, float(settings.get("tts_audio_volume", 1.0)))
        audio_map: list[str] = []
        if has_voice and voice_idx is not None:
            if info.has_audio and orig_vol > 0.01:
                filters.append(f"[0:a]volume={orig_vol:.2f}[aorig]")
                filters.append(f"[{voice_idx}:a]volume={tts_vol:.2f}[atts]")
                filters.append("[aorig][atts]amix=inputs=2:duration=first:dropout_transition=2[aout]")
            else:
                filters.append(f"[{voice_idx}:a]volume={tts_vol:.2f}[aout]")
            audio_map = ["-map", "[aout]"]
        elif info.has_audio:
            audio_map = ["-map", "0:a?"]

        script_path = tmp_dir / "filters.txt"
        script_path.write_text(";\n".join(filters), encoding="utf-8")

        crf = max(16, min(32, int(settings.get("output_crf", 21))))
        use_qsv = bool(settings.get("prefer_qsv", True) and supports_qsv())
        trim_args = ["-t", f"{total_dur:.2f}"] if max_duration_sec else []

        def _build_cmd(encoder: str) -> list[str]:
            if encoder == "h264_qsv":
                v_args = ["-c:v", "h264_qsv", "-global_quality", str(crf)]
            else:
                v_args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf)]
            return [
                ffmpeg, "-y",
                *inputs,
                "-/filter_complex", str(script_path),
                "-map", "[vout]",
                *audio_map,
                *trim_args,
                *v_args,
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(out_path),
            ]

        encoders_to_try = ["h264_qsv", "libx264"] if use_qsv else ["libx264"]
        last_err = ""
        for enc in encoders_to_try:
            if log_cb:
                log_cb(f"INFO: Đang render MP4 bằng {enc}...")
            rc, stderr = _run_ffmpeg_with_progress(
                _build_cmd(enc), cwd=tmp_dir, duration=total_dur,
                progress_cb=progress_cb, cancel_cb=cancel_cb,
            )
            if rc == 0 and out_path.exists() and out_path.stat().st_size > 0:
                if progress_cb:
                    progress_cb(100.0, "Render hoàn tất")
                if log_cb:
                    log_cb(f"INFO: Xuất video thành công ({enc}) -> {out_path}")
                return out_path
            last_err = stderr[-800:]
            if enc == "h264_qsv" and log_cb:
                log_cb("WARN: Intel QSV không khả dụng trên video/driver này, chuyển sang CPU libx264...")

        raise RuntimeError(f"FFmpeg render thất bại:\n{last_err}")
