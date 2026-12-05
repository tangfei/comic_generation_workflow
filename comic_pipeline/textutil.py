# -*- coding: utf-8 -*-
"""文本工具：文件读取、编码自动识别、小说分段、提示词辅助。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from comic_pipeline import settings as config

from .logger import get_logger

log = get_logger(__name__)


class UnsupportedFileError(ValueError):
    """上传的不是文本格式文件（需求 4.1：提示"仅支持文本格式文件"）。"""


# =============================================================================
# 编码识别与读取
# =============================================================================


def detect_and_decode(raw: bytes) -> tuple[str, str]:
    """
    自动识别编码并解码。

    返回 (文本, 使用的编码)。全部失败时用 utf-8 + 忽略错误兜底。
    """
    # 1) BOM 优先
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace"), "utf-8-sig"
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le", errors="replace"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be", errors="replace"), "utf-16-be"

    # 2) 候选编码逐个严格解码
    for enc in config.ENCODING_CANDIDATES:
        if enc in ("utf-16-le", "utf-16-be", "latin-1"):
            continue  # 这两个太宽松，放到最后
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue

    # 3) chardet 猜测
    try:
        import chardet  # type: ignore

        guess = chardet.detect(raw) or {}
        enc = guess.get("encoding")
        if enc:
            try:
                return raw.decode(enc), enc
            except (UnicodeDecodeError, LookupError):
                pass
    except Exception as exc:  # noqa: BLE001
        log.debug("chardet 不可用或识别失败：%s", exc)

    # 4) 兜底
    try:
        return raw.decode("utf-16"), "utf-16"
    except (UnicodeDecodeError, LookupError):
        pass
    return raw.decode("utf-8", errors="replace"), "utf-8(容错)"


def read_text_file(path: str | Path) -> tuple[str, str, str]:
    """
    读取文本文件。

    返回 (文本, 编码, 文件名)。非文本扩展名抛 UnsupportedFileError。
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在：{p}")
    ext = p.suffix.lower()
    if ext and ext not in config.SUPPORTED_TEXT_EXTENSIONS:
        raise UnsupportedFileError(f"仅支持文本格式文件，当前文件类型为 {ext}")

    raw = p.read_bytes()
    if b"\x00" in raw[:4096] and ext not in (".txt", ".md", ""):
        # 含大量 NUL 的通常不是纯文本
        raise UnsupportedFileError("仅支持文本格式文件")

    text, enc = detect_and_decode(raw)
    text = normalize_novel(text)
    log.info("读取文件 %s（编码 %s，字符数 %d）", p.name, enc, len(text))
    return text, enc, p.name


def normalize_novel(text: str) -> str:
    """统一换行、去掉零宽字符与多余空行。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# =============================================================================
# 小说分段（长文分批送入模型）
# =============================================================================


def split_into_chunks(
    text: str, chunk_size: int | None = None, overlap: int | None = None
) -> list[str]:
    """Use the source-exact bounded planner for callers that need text only."""
    return [chunk for _, chunk in chunk_with_offsets(text, chunk_size, overlap)]


def chapter_markers(text: str) -> list[tuple[int, str]]:
    pattern = (
        r"(?m)^[ \t]*(?:#{1,6}[ \t]+)?(?:"
        r"第[零〇一二三四五六七八九十百千万0-9]+[章节回卷部篇]|序章|楔子|终章|尾声|后记|番外|"
        r"(?:Chapter|Part|Book)[ \t]+(?:\d+|(?-i:[IVXLCDM]+))\b|"
        r"Chapter[ \t]+(?:one|two|three|four|five|six|seven|eight|nine|ten)(?=[ \t]*[:.—–-]|[ \t]*$)|"
        r"(?:Prologue|Epilogue)(?=[ \t]*[:.—–-]|[ \t]*$)"
        r")[^\n]*"
    )
    return [
        (match.start(), re.sub(r"^#{1,6}[ \t]+", "", match.group().strip())[:120])
        for match in re.finditer(pattern, text, re.IGNORECASE)
    ]


def chunk_with_offsets(
    text: str, chunk_size: int | None = None, overlap: int | None = None
) -> list[tuple[int, str]]:
    """Exact substrings of normalized source, bounded even for one long line.

    Prefer chapter/paragraph/sentence boundaries in the last half of a chunk.
    Offsets never use text search, so repeated prose and overlap remain exact.
    """
    text = normalize_novel(text)
    size = int(chunk_size or config.CHUNK_SIZE)
    ov = int(config.CHUNK_OVERLAP if overlap is None else overlap)
    if size < 2 or ov < 0 or ov >= size:
        raise ValueError("分段长度须大于1，重叠长度须在0与分段长度之间")
    result = []
    start = 0
    headings = [offset for offset, _ in chapter_markers(text)]
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            lower = start + max(ov + 1, size // 2)
            choices = [point for point in headings if lower <= point <= end]
            if choices:
                end = choices[-1]
            else:
                for delimiter in ("\n\n", "\n", "。", "！", "？", ".", "!", "?"):
                    point = text.rfind(delimiter, lower, end)
                    if point >= lower:
                        end = point + len(delimiter)
                        break
        result.append((start, text[start:end]))
        if end == len(text):
            break
        start = max(start + 1, end - ov)
    return result


# =============================================================================
# 文本小工具
# =============================================================================


def truncate(text: str, limit: int, tail: str = "…") -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + tail


def clean_model_text(text: str) -> str:
    """清理模型输出里常见的 markdown 包裹与多余空白。"""
    if not text:
        return ""
    t = text.strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return t.strip()


def unescape_text(text: str) -> str:
    """
    还原模型输出里的 HTML 转义（`&#39;` → `'`、`&quot;` → `"` 等）。

    必须在 JSON 解析**之后**按字段调用：解析前还原会把 `&quot;` 变成裸引号，
    直接把 JSON 结构弄坏。
    """
    if not text or "&" not in text:
        return text or ""
    if not re.search(r"&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);", text):
        return text
    import html

    return html.unescape(text)


def parse_json_block(text: str, expect: str = "object"):
    """
    从模型输出里稳健地抽取 JSON。

    先直接解析；失败则从第一个 { 或 [ 开始做括号配对扫描。
    expect: "object" 或 "array"。
    """
    t = clean_model_text(text)
    if not t:
        return None

    expected_type = dict if expect == "object" else list
    try:
        parsed = json.loads(t)
        return parsed if isinstance(parsed, expected_type) else None
    except json.JSONDecodeError:
        pass
    # Repair only JSON-looking responses, never convert ordinary prose into data.
    from json_repair import repair_json

    start = t.find("{" if expect == "object" else "[")
    if start < 0:
        return None
    try:
        parsed = repair_json(t[start:], return_objects=True, skip_json_loads=True)
    except (ValueError, TypeError, RecursionError):
        return None
    if isinstance(parsed, expected_type) and parsed:
        log.info("已修复模型JSON格式；继续校验业务字段")
        return parsed
    log.warning("模型未返回可解析的JSON%s", "对象" if expect == "object" else "数组")
    return None


def split_dialogue_lines(text: str) -> list[str]:
    """把一段对话文本按换行/分号拆成多条。"""
    if not text:
        return []
    parts = re.split(r"[\n；;]+", text)
    return [p.strip() for p in parts if p.strip()]


def guess_speaker(line: str) -> tuple[str, str]:
    """从"林晚：你好"这类文本里拆出 (说话人, 内容)。"""
    m = re.match(r"^\s*([^：:]{1,12})\s*[：:]\s*(.+)$", line or "")
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", (line or "").strip()
