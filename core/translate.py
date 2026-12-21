"""Xử lý file SRT và dịch thuật AI (Google Gemini / OpenAI / OpenRouter / Grok)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from core.config import PROVIDER_DEFAULTS, get_api_keys

LogFn = Optional[Callable[[str], None]]
ProgressFn = Optional[Callable[[float, str], None]]
CancelFn = Optional[Callable[[], bool]]

_TS_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)


@dataclass
class SrtItem:
    index: int
    start: float  # seconds
    end: float    # seconds
    text: str


def fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _parse_ts(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000.0


def parse_srt_text(raw: str) -> list[SrtItem]:
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    blocks = re.split(r"\n{2,}", raw.strip())
    items: list[SrtItem] = []
    idx = 1
    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        ts_idx = -1
        m = None
        for i, ln in enumerate(lines[:3]):
            mm = _TS_RE.search(ln)
            if mm:
                ts_idx = i
                m = mm
                break
        if m is None:
            continue
        start = _parse_ts(*m.groups()[:4])
        end = _parse_ts(*m.groups()[4:])
        text = "\n".join(lines[ts_idx + 1 :]).strip()
        if text:
            items.append(SrtItem(index=idx, start=start, end=max(end, start + 0.1), text=text))
            idx += 1
    return items


def read_srt(path: str | Path) -> list[SrtItem]:
    p = Path(path)
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin-1"):
        try:
            return parse_srt_text(p.read_text(encoding=enc))
        except UnicodeDecodeError:
            continue
    return parse_srt_text(p.read_text(encoding="utf-8", errors="replace"))


def format_srt(items: list[SrtItem]) -> str:
    out_lines: list[str] = []
    for i, item in enumerate(items, start=1):
        out_lines.append(str(i))
        out_lines.append(f"{fmt_srt_time(item.start)} --> {fmt_srt_time(item.end)}")
        out_lines.append(item.text.strip())
        out_lines.append("")
    return "\n".join(out_lines)


def write_srt(items: list[SrtItem], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(format_srt(items), encoding="utf-8")
    return p


def _build_translation_prompt(batch: list[SrtItem], style_prompt: str, glossary: str) -> str:
    payload = [{"id": it.index, "text": it.text} for it in batch]
    rules = [
        "Bạn là biên dịch viên phụ đề phim chuyên nghiệp sang tiếng Việt.",
        "Yêu cầu BẮT BUỘC:",
        "- Trả về DUY NHẤT một mảng JSON hợp lệ theo định dạng: [{\"id\": 1, \"text\": \"...\"}, ...]",
        "- Giữ nguyên chính xác số lượng phần tử và trường \"id\" của từng câu.",
        "- Không thêm giải thích, không bọc markdown nếu không cần thiết.",
    ]
    if style_prompt.strip():
        rules.append(f"- Phong cách dịch: {style_prompt.strip()}")
    if glossary.strip():
        rules.append(f"- Quy tắc xưng hô / từ điển nhân vật:\n{glossary.strip()}")
    return "\n".join(rules) + "\n\nDữ liệu cần dịch:\n" + json.dumps(payload, ensure_ascii=False)


def _extract_json_array(text: str) -> list[dict]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Phản hồi API không phải JSON array.")
    return data


def _call_provider(provider: str, model: str, base_url: str, api_key: str, prompt: str) -> str:
    if provider == "Google Gemini":
        from google import genai

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(model=model, contents=prompt)
        return str(resp.text or "")

    from openai import OpenAI

    url = base_url.strip() or PROVIDER_DEFAULTS.get(provider, {}).get("base_url", "")
    kwargs: dict = {"api_key": api_key}
    if url:
        kwargs["base_url"] = url
    client = OpenAI(**kwargs)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You translate SRT subtitles into natural Vietnamese and reply with JSON only."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    return str(resp.choices[0].message.content or "")


def test_api_connection(provider: str, model: str, base_url: str, api_key: str) -> str:
    if not api_key.strip():
        raise ValueError("Chưa nhập API key.")
    reply = _call_provider(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key.strip(),
        prompt="Trả lời đúng 1 từ: OK",
    )
    return reply.strip()[:120]


def translate_srt_items(
    items: list[SrtItem],
    settings: dict,
    batch_size: int = 40,
    progress_cb: ProgressFn = None,
    log_cb: LogFn = None,
    cancel_cb: CancelFn = None,
) -> list[SrtItem]:
    """Dịch danh sách phụ đề SRT theo từng lô, tự xoay API key nếu có nhiều key."""
    if not items:
        return []
    tr = settings.get("translation", {})
    provider = str(tr.get("provider", "Google Gemini"))
    model = str(tr.get("model") or PROVIDER_DEFAULTS.get(provider, {}).get("model", "gemini-2.5-flash"))
    base_url = str(tr.get("base_url", ""))
    style_prompt = str(tr.get("style_prompt", ""))
    glossary = str(tr.get("glossary", ""))

    keys = get_api_keys(settings, provider)
    if not keys:
        raise ValueError(
            f"Chưa có API key cho {provider}. Vào mục 'Cấu hình dịch thuật' để nhập key mới."
        )

    translated: list[SrtItem] = []
    total = len(items)
    key_idx = 0

    for start_i in range(0, total, batch_size):
        if cancel_cb and cancel_cb():
            raise RuntimeError("Đã hủy dịch phụ đề.")
        batch = items[start_i : start_i + batch_size]
        prompt = _build_translation_prompt(batch, style_prompt, glossary)

        last_err: Exception | None = None
        parsed_map: dict[int, str] | None = None
        for attempt in range(len(keys)):
            cur_key = keys[(key_idx + attempt) % len(keys)]
            try:
                if log_cb:
                    log_cb(
                        f"INFO: Dịch câu {start_i + 1}-{min(start_i + batch_size, total)}/{total} "
                        f"({provider} · {model})..."
                    )
                raw = _call_provider(provider, model, base_url, cur_key, prompt)
                arr = _extract_json_array(raw)
                parsed_map = {
                    int(entry["id"]): str(entry.get("text", "")).strip()
                    for entry in arr
                    if isinstance(entry, dict) and "id" in entry
                }
                key_idx = (key_idx + attempt) % len(keys)
                break
            except Exception as exc:
                last_err = exc
                if log_cb:
                    log_cb(f"WARN: Lỗi key #{(key_idx + attempt) % len(keys) + 1}: {exc}")

        if parsed_map is None:
            raise RuntimeError(f"Dịch thất bại ở lô {start_i + 1}: {last_err}")

        for it in batch:
            vi_text = parsed_map.get(it.index, it.text).strip() or it.text
            translated.append(SrtItem(index=it.index, start=it.start, end=it.end, text=vi_text))

        if progress_cb:
            pct = len(translated) / total * 100.0
            progress_cb(pct, f"Đã dịch {len(translated)}/{total} câu")

    return translated
