"""Cấu hình ứng dụng & nạp PATH Windows (FFmpeg / FFprobe / Git / VS Code)."""

from __future__ import annotations

import json
import os
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any


def ensure_windows_path() -> None:
    """Đảm bảo luôn tìm thấy FFmpeg/FFprobe/Git/VS Code kể cả khi mở từ terminal cũ."""
    extra_paths = [
        str(Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links"),
        r"C:\Program Files\Git\cmd",
        str(Path.home() / "AppData" / "Local" / "Programs" / "Microsoft VS Code" / "bin"),
    ]
    if os.name == "nt":
        try:
            import winreg

            for hive, sub in (
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                (winreg.HKEY_CURRENT_USER, r"Environment"),
            ):
                with winreg.OpenKey(hive, sub) as k:
                    val, _ = winreg.QueryValueEx(k, "Path")
                    extra_paths.extend(p for p in str(val).split(";") if p)
        except Exception:
            pass
    cur = os.environ.get("PATH", "").split(";")
    for p in extra_paths:
        if p and os.path.isdir(p) and p not in cur:
            cur.append(p)
    os.environ["PATH"] = ";".join(cur)


ensure_windows_path()

APP_DIR = Path.home() / "AppData" / "Local" / "VietsubStudio"
SETTINGS_FILE = APP_DIR / "settings.json"
DEFAULT_OUTPUT_DIR = Path.home() / "Documents" / "Vietsub Studio" / "Thanh pham"
DEFAULT_WORK_DIR = Path.home() / "Documents" / "Vietsub Studio" / "_du_lieu"

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "Google Gemini": {
        "model": "gemini-2.5-flash",
        "base_url": "",
    },
    "OpenAI (GPT)": {
        "model": "gpt-4o-mini",
        "base_url": "https://api.openai.com/v1",
    },
    "OpenRouter": {
        "model": "google/gemini-2.5-flash",
        "base_url": "https://openrouter.ai/api/v1",
    },
    "Grok (xAI)": {
        "model": "grok-2-latest",
        "base_url": "https://api.x.ai/v1",
    },
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "output_dir": str(DEFAULT_OUTPUT_DIR),
    "work_dir": str(DEFAULT_WORK_DIR),
    "ocr_mode": "ocr",  # "ocr" | "whisper" | "whisper_ocr"
    "source_lang": "zh",
    "ocr_fps": 1.0,
    "whisper_model": "base",
    "sub_blur_enabled": True,
    "sub_blur_mode": "always",  # "always" | "srt"
    "sub_blur_strength": 12,
    "sub_region": [0.10, 0.80, 0.80, 0.13],  # normalized x, y, w, h
    "vi_sub_enabled": True,
    "vi_sub_font_size": 24,
    "vi_sub_margin_v": 28,
    "vi_sub_color": "#FFFFFF",
    "vi_sub_outline": "#000000",
    "logo_blur_enabled": False,
    "logo_blur_strength": 18,
    "logo_blur_regions": [],  # list of [nx, ny, nw, nh]
    "custom_logo_enabled": False,
    "custom_logo_path": "",
    "custom_logo_pos": [0.84, 0.04, 0.12],  # [nx, ny, nw]
    "tts_enabled": True,
    "tts_voice": "vi-VN-HoaiMyNeural",
    "tts_speed": 1.0,
    "tts_trim_silence": True,
    "orig_audio_volume": 0.22,
    "tts_audio_volume": 1.0,
    "prefer_qsv": True,
    "output_crf": 21,
    "translation": {
        "provider": "Google Gemini",
        "model": "gemini-2.5-flash",
        "base_url": "",
        "api_keys": {},  # stored per-provider only when user enters them
        "glossary": "",
        "style_prompt": "Dịch tự nhiên, ngắn gọn, chuẩn văn phong thuyết minh phim Việt Nam. Giữ nhất quán cách xưng hô theo ngữ cảnh.",
    },
    "review_before_run": False,
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict[str, Any]:
    if not SETTINGS_FILE.exists():
        return deepcopy(DEFAULT_SETTINGS)
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return _deep_merge(DEFAULT_SETTINGS, data)
    except Exception:
        pass
    return deepcopy(DEFAULT_SETTINGS)


def save_settings(settings: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def get_api_key(settings: dict[str, Any], provider: str | None = None) -> str:
    tr = settings.get("translation", {})
    p = provider or tr.get("provider", "Google Gemini")
    keys = tr.get("api_keys", {})
    raw = str(keys.get(p, "")).strip()
    if raw:
        return raw.splitlines()[0].strip()
    return ""


def get_api_keys(settings: dict[str, Any], provider: str | None = None) -> list[str]:
    tr = settings.get("translation", {})
    p = provider or tr.get("provider", "Google Gemini")
    raw = str(tr.get("api_keys", {}).get(p, "")).strip()
    return [line.strip() for line in raw.splitlines() if line.strip()]


def which_ffmpeg() -> str | None:
    ensure_windows_path()
    return shutil.which("ffmpeg")


def which_ffprobe() -> str | None:
    ensure_windows_path()
    return shutil.which("ffprobe")


def safe_filename(name: str) -> str:
    bad = '<>:"/\\|?*'
    cleaned = "".join("_" if c in bad else c for c in name).strip().strip(".")
    return cleaned[:100] or "video"
