"""Bounded, sequential long-novel processing with source-exact checkpoints.

Character budgets are a configurable conservative proxy, not a token count.
Context-length errors subdivide source spans; transport errors never silently
skip material. Cached source results and summaries remain auditable on disk.
"""

import hashlib
import json
import os
import time
import uuid
from bisect import bisect_right
from pathlib import Path
from types import SimpleNamespace

from . import settings as config
from .textutil import chapter_markers, chunk_with_offsets, normalize_novel

VERSION = 4


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def message_chars(messages):
    return sum(len(str(m.get("content", ""))) for m in messages)


def context_error(error):
    text = str(error).lower()
    return any(
        value in text
        for value in (
            "context_length_exceeded",
            "maximum context length",
            "context window",
            "prompt is too long",
            "too many tokens",
            "上下文长度",
            "超出上下文",
            "输出被截断",
        )
    )


def valid_result(value, kind):
    if not isinstance(value, dict) or not value:
        return False
    required = {
        "analysis": ("summary",),
        "index": ("characters",),
        "refine": ("cells",),
        "chapter-refine": ("cells",),
        "chapter-plan": ("starts",),
    }.get(kind, ())
    if any(key not in value for key in required):
        return False
    if kind == "chapter-refine" and not value.get("cells"):
        return False
    if "starts" in value and (
        not isinstance(value["starts"], list)
        or any(not isinstance(row, dict) for row in value["starts"])
    ):
        return False
    for key in ("characters", "scenes", "events", "anchors", "cells", "conflicts", "key_points"):
        if key in value and not isinstance(value[key], list):
            return False
    for key in ("characters", "scenes", "events", "anchors", "cells"):
        if any(not isinstance(row, dict) for row in value.get(key, [])):
            return False
    for person in value.get("characters", []):
        if "aliases" in person and (
            not isinstance(person["aliases"], list)
            or any(not isinstance(alias, str) for alias in person["aliases"])
        ):
            return False
        if "states" in person and (
            not isinstance(person["states"], list)
            or any(not isinstance(state, dict) for state in person["states"])
        ):
            return False
    return True


def covered_chars(records):
    end = 0
    total = 0
    for row in sorted(records, key=lambda r: r["start"]):
        total += max(0, row["end"] - max(end, row["start"]))
        end = max(end, row["end"])
    return total


def roster(characters, text, budget=1800):
    ranked = sorted(
        characters,
        key=lambda c: (
            not (str(getattr(c, "name", "")) in text or any(a in text for a in c.aliases if a)),
            -len(str(c.name)) if str(c.name) in text else 0,
            getattr(c, "is_extra", False),
        ),
    )
    rows = []
    used = 2
    for c in ranked:
        row = {"name": c.name, "aliases": list(c.aliases)[:8], "identity": str(c.identity)[:80]}
        cost = len(json.dumps(row, ensure_ascii=False)) + 2
        if used + cost <= budget:
            rows.append(row)
            used += cost
    return rows


def memory(records, chunk, budget):
    if not records or budget <= 0:
        return ""
    latest = records[-1]["result"]
    rolling = str(
        latest.get("continuity_summary") or latest.get("summary") or latest.get("core_task") or ""
    )
    sections = ["前文概要：" + rolling[: max(100, budget // 2)]]
    entities = {}
    for record in records:
        for row in record["result"].get("characters", []):
            if isinstance(row, dict) and row.get("name"):
                name = str(row["name"])
                previous = entities.get(name, {})
                entities[name] = {**previous, **{key: value for key, value in row.items() if value}}
    # Retrieve matching characters first; never send the complete novel roster.
    ranked = sorted(
        entities.values(),
        key=lambda r: (
            not (
                str(r["name"]) in chunk
                or any(alias in chunk for alias in r.get("aliases", []) if alias)
            ),
            -len(str(r["name"])) if str(r["name"]) in chunk else 0,
            r.get("is_extra", False),
        ),
    )
    for row in ranked:
        snapshot = {k: row[k] for k in ("name", "aliases", "identity", "appearance") if row.get(k)}
        current_states = row.get("states") or []
        if isinstance(current_states, list):
            snapshot["recent_states"] = [
                {
                    "name": str(state.get("name", ""))[:80],
                    "description": str(state.get("description", ""))[:140],
                    "chapter": str(state.get("chapter", ""))[:80],
                }
                for state in current_states[-2:]
                if isinstance(state, dict)
            ]
        value = "人物：" + json.dumps(snapshot, ensure_ascii=False)
        if len("\n".join(sections)) + len(value) + 1 <= budget:
            sections.append(value)
    # Archive every segment; retrieve earlier milestones within remaining budget.
    earlier = records[:-1]
    if earlier:
        relevant_names = [str(row["name"]) for row in ranked if str(row["name"]) in chunk][:12]
        ranked_archive = sorted(
            earlier,
            key=lambda record: sum(name in record.get("summary", "") for name in relevant_names),
            reverse=True,
        )
        samples = ranked_archive[:3] + [earlier[0]] + earlier[-2:]
        for record in samples:
            value = (
                "前文事件："
                + str(record["result"].get("summary") or record["result"].get("core_task") or "")[
                    :350
                ]
            )
            if len("\n".join(sections)) + len(value) + 1 <= budget:
                sections.append(value)
    return "\n".join(sections)[:budget]


class InvalidModelResult(ValueError):
    pass


class LongNovelCancelled(RuntimeError):
    pass


class Runner:
    def __init__(self, project, client, kind, progress=None, cancelled=None):
        self.project = project
        self.text = normalize_novel(project.novel_text)
        self.chapters = chapter_markers(self.text)
        self.chapter_offsets = [offset for offset, _ in self.chapters]
        self.source_hash = hashlib.sha256(self.text.encode()).hexdigest()
        self.client = client
        self.kind = kind
        self.progress = progress or (lambda message, value: None)
        self.cancelled = cancelled or (lambda: False)
        self.budget = int(config.LONG_NOVEL_INPUT_CHARS)
        self.root = (
            Path(config.PROJECT_DIR) / project.id / "longbook" / self.source_hash[:20] / kind
        )
        if (
            config.LONG_NOVEL_MEMORY_CHARS < 0
            or config.LONG_NOVEL_MIN_CHUNK < 64
            or self.budget < 2048
        ):
            raise ValueError("长篇配置无效：记忆预算不可为负，最小片段至少64字，输入预算至少2048字")
        seed_path = self.root / "seed-roster.json"
        try:
            seed = json.loads(seed_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seed = [
                {
                    "name": c.name,
                    "aliases": list(c.aliases),
                    "identity": str(c.identity),
                    "is_extra": c.is_extra,
                }
                for c in project.characters
            ]
            atomic_json(seed_path, seed)
        self.initial_characters = [SimpleNamespace(**row) for row in seed]
        self.records = []
        self.cache_hits = 0

    def check_cancelled(self):
        if self.cancelled():
            raise LongNovelCancelled("用户已取消；已完成片段可在下次继续")

    def call(self, messages, label):
        self.check_cancelled()
        if message_chars(messages) > self.budget:
            raise ValueError(
                f"prompt is too long: {message_chars(messages)} > {self.budget} chars ({label})"
            )
        digest = fingerprint(
            {
                "version": VERSION,
                "model": str(getattr(self.client, "model", "")),
                "endpoint": str(getattr(self.client, "base_url", "")),
                "messages": messages,
                "output_tokens": config.LONG_NOVEL_OUTPUT_TOKENS,
            }
        )
        path = self.root / "calls" / (digest + ".json")
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("fingerprint") == digest and valid_result(saved.get("result"), self.kind):
                self.cache_hits += 1
                return saved["result"]
        except (OSError, ValueError):
            pass
        result = self.client.chat_json(
            messages, expect="object", json_mode=True, max_tokens=config.LONG_NOVEL_OUTPUT_TOKENS
        )
        if not valid_result(result, self.kind):
            raise InvalidModelResult(f"{label}未返回有效JSON对象；检查点已保留")
        atomic_json(path, {"fingerprint": digest, "result": result, "label": label})
        return result

    def manifest(self, status="running", error=""):
        total = len(self.text)
        covered = covered_chars(self.records)
        value = {
            "version": VERSION,
            "kind": self.kind,
            "source_hash": self.source_hash,
            "source_length": total,
            "covered_chars": covered,
            "coverage": covered / max(1, total),
            "completed_chunks": len(self.records),
            "cache_hits": self.cache_hits,
            "status": status,
            "error": error,
            "updated": time.time(),
            "segments": [
                {k: r[k] for k in ("start", "end", "chapter", "summary")} for r in self.records
            ],
        }
        atomic_json(self.root / "manifest.json", value)
        return value

    def iterate(self, make_messages):
        chunks = chunk_with_offsets(
            self.text, config.LONG_NOVEL_CHUNK_SIZE, config.LONG_NOVEL_OVERLAP
        )
        pending = [(start, start + len(chunk)) for start, chunk in chunks]
        starts = [start for start, _ in chunks]
        plan_key = fingerprint(
            {
                "version": VERSION,
                "chunk_size": config.LONG_NOVEL_CHUNK_SIZE,
                "overlap": config.LONG_NOVEL_OVERLAP,
                "budget": self.budget,
                "model": str(getattr(self.client, "model", "")),
            }
        )
        same_plan = False
        plan_path = self.root / "plan.json"
        try:
            saved = json.loads(plan_path.read_text(encoding="utf-8"))
            if saved.get("fingerprint") == plan_key:
                spans = saved["spans"]
                if (
                    spans
                    and all(0 <= a < b <= len(self.text) for a, b in spans)
                    and covered_chars([{"start": a, "end": b} for a, b in spans]) == len(self.text)
                ):
                    pending = [tuple(span) for span in spans]
                    same_plan = True
        except (OSError, ValueError, KeyError, TypeError):
            pass

        def save_plan():
            atomic_json(plan_path, {"fingerprint": plan_key, "spans": pending})

        save_plan()

        self.manifest()
        try:
            i = 0
            while i < len(pending):
                self.check_cancelled()
                start, end = pending[i]
                chunk = self.text[start:end]
                self.progress(
                    f"全文分段：{i + 1}/{len(pending)}，已覆盖 {covered_chars(self.records):,}/{len(self.text):,} 字",
                    covered_chars(self.records) / max(1, len(self.text)),
                )
                prior = memory(self.records, chunk, config.LONG_NOVEL_MEMORY_CHARS)
                messages = make_messages(
                    chunk, max(1, bisect_right(starts, start)), len(chunks), prior
                )
                try:
                    result = None
                    if same_plan and self.kind == "index":
                        try:
                            segment = json.loads(
                                (
                                    self.root / "segments" / f"{start:010d}-{end:010d}.json"
                                ).read_text(encoding="utf-8")
                            )
                            if (
                                segment.get("start") == start
                                and segment.get("end") == end
                                and valid_result(segment.get("result"), self.kind)
                            ):
                                result = segment["result"]
                                self.cache_hits += 1
                        except (OSError, ValueError, TypeError):
                            pass
                    if result is None:
                        result = self.call(messages, f"{start}:{end}")
                except Exception as exc:
                    # Invalid JSON or context overflow can recover on smaller source spans.
                    # Network/auth errors must stop rather than multiplying requests.
                    if (
                        context_error(exc) or isinstance(exc, InvalidModelResult)
                    ) and end - start > config.LONG_NOVEL_MIN_CHUNK * 2:
                        middle = start + (end - start) // 2
                        overlap = min(100, (end - start) // 8)
                        pending[i : i + 1] = [(start, middle), (middle - overlap, end)]
                        save_plan()
                        continue
                    raise
                primary_start = max(start, self.records[-1]["end"] if self.records else 0)
                chapter_index = bisect_right(self.chapter_offsets, primary_start) - 1
                heading = (
                    self.chapters[chapter_index][1] if chapter_index >= 0 else f"正文片段 {i + 1}"
                )
                row = {
                    "start": start,
                    "end": end,
                    "chapter": heading,
                    "summary": str(result.get("summary") or result.get("core_task") or "")[:1200],
                    "result": result,
                }
                self.records.append(row)
                atomic_json(self.root / "segments" / f"{start:010d}-{end:010d}.json", row)
                self.manifest()
                yield row
                i += 1
            self.manifest("complete")
            self.progress(
                f"全文分段完成：{len(self.records)} 段，覆盖 {len(self.text):,}/{len(self.text):,} 字",
                1.0,
            )
        except Exception as exc:
            self.manifest(
                "cancelled"
                if isinstance(exc, LongNovelCancelled) or self.cancelled()
                else "failed",
                str(exc)[:600],
            )
            raise

    def reduce(self, values, make_messages, compact=lambda value: value):
        """Bounded fan-in; never pass all book results in one merge request."""
        if len(values) == 1:
            return values[0]
        self.manifest("merging")
        values = [compact(value) for value in values]
        level = 0
        while len(values) > 1:
            next_level = []
            index = 0
            while index < len(values):
                self.check_cancelled()
                group = [values[index]]
                while index + len(group) < len(values) and len(group) < 4:
                    candidate = group + [values[index + len(group)]]
                    if message_chars(make_messages(candidate)) > self.budget:
                        break
                    group = candidate
                if len(group) == 1 and index + 1 < len(values):
                    raise ValueError(
                        "汇总输入预算不足，请提高 LONG_NOVEL_INPUT_CHARS 或缩小汇总字段"
                    )
                if len(group) == 1:
                    next_level.append(group[0])
                else:
                    self.progress(
                        f"分层汇总：第 {level + 1} 层，{index + 1}—{index + len(group)}/{len(values)}",
                        1.0,
                    )
                    merged = self.call(make_messages(group), f"merge:{level}:{index}")
                    next_level.append(merged if len(group) == len(values) else compact(merged))
                index += len(group)
            values = next_level
            level += 1
        self.manifest("complete")
        return values[0] if values else {}


def overview_compact(value):
    return {
        "summary": str(value.get("summary", ""))[:900],
        "plotline": str(value.get("plotline", ""))[:1200],
        "key_points": [str(v)[:120] for v in value.get("key_points", [])[:12]],
        "style": str(value.get("style", ""))[:80],
    }


def refine_compact(value):
    # Keep candidates distributed across the source, including the ending.
    out = {k: value[k] for k in ("core_task", "digest", "continuity_summary") if k in value}
    for key, limit in (("anchors", 6), ("cells", 8)):
        rows = value.get(key, [])
        selected = (
            [rows[round(i * (len(rows) - 1) / (limit - 1))] for i in range(limit)]
            if len(rows) > limit
            else rows
        )
        out[key] = [
            {k: (str(v)[:140] if isinstance(v, str) else v) for k, v in row.items()}
            for row in selected
            if isinstance(row, dict)
        ]
    return out


def progress_for(project):
    digest = hashlib.sha256(normalize_novel(project.novel_text).encode()).hexdigest()[:20]
    root = Path(config.PROJECT_DIR) / project.id / "longbook" / digest
    result = []
    for path in root.glob("*/manifest.json"):
        try:
            result.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return result


def locate_evidence(text, evidence):
    import unicodedata

    evidence = str(evidence or "").strip().strip('“”"「」')
    if not evidence:
        return None
    direct = text.find(evidence)
    if direct >= 0:
        return direct, direct + len(evidence)

    def normalized(value):
        chars, offsets = [], []
        for index, char in enumerate(value):
            if char.isspace():
                continue
            for part in unicodedata.normalize("NFKC", char):
                chars.append(
                    part.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"}))
                )
                offsets.append(index)
        return "".join(chars), offsets

    needle, _ = normalized(evidence)
    haystack, positions = normalized(text)
    start = haystack.find(needle)
    if len(needle) < 6 or start < 0 or haystack.find(needle, start + 1) >= 0:
        return None
    return positions[start], positions[start + len(needle) - 1] + 1
