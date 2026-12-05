"""Stable character state identities and lossless exact-duplicate consolidation."""

import copy
import re


def chapter_order(value):
    text = re.sub(r"\s+", "", str(value or ""))
    if any(word in text for word in ("序章", "楔子", "序幕")):
        return (0, 0)
    match = re.search(r"(?:第)?(\d+)(?:[-.](\d+))?(?:章|话|节|回)", text)
    if match:
        return (int(match[1]), int(match[2] or 0))
    if text.isdigit():
        return (int(text), 0)
    match = re.search(r"(?:第)?([零〇一二两三四五六七八九十百千万]+)(?:章|话|节|回)", text)
    if match:
        digits = dict(zip("零〇一二两三四五六七八九", (0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
        number = match[1]
        if not any(char in number for char in "十百千万"):
            return (int("".join(str(digits[char]) for char in number)), 0)
        total = section = current = 0
        for char in number:
            if char in digits:
                current = digits[char]
            elif char == "万":
                total += (section + current) * 10000
                section = current = 0
            else:
                section += (current or 1) * {"十": 10, "百": 100, "千": 1000}[char]
                current = 0
        return (total + section + current, 0)
    return (10**9, 0)


def state_key(row):
    name, chapter, description = (
        re.sub(r"\s+", "", str(row.get(key, "") or "")).casefold()
        for key in ("name", "chapter", "description")
    )
    order = chapter_order(chapter)
    chapter = str(order) if order[0] < 10**9 else chapter
    return name, chapter, description


def consolidate(rows):
    output = []
    for incoming in rows:
        row = copy.deepcopy(incoming)
        existing = next(
            (
                item
                for item in output
                if row.get("id") == item.get("id")
                or row.get("id") in item.get("legacy_ids", [])
                or state_key(item) == state_key(row)
            ),
            None,
        )
        if existing is None:
            output.append(row)
            continue
        canonical = existing["id"]
        aliases = list(
            dict.fromkeys(
                existing.get("legacy_ids", [])
                + row.get("legacy_ids", [])
                + ([row["id"]] if row["id"] != canonical else [])
            )
        )
        versions = []
        for item in (existing, row):
            history = list(item.get("versions", []))
            if item.get("image") and not any(v.get("path") == item["image"] for v in history):
                history.append(
                    {
                        "path": item["image"],
                        "revision": "retained",
                        "description": item.get("description", ""),
                    }
                )
            for version in history:
                if version.get("path") and not any(
                    v.get("path") == version["path"] for v in versions
                ):
                    versions.append(version)
        evidence = list(
            dict.fromkeys(
                existing.get("evidence_variants", [])
                + row.get("evidence_variants", [])
                + [item.get("evidence", "") for item in (existing, row) if item.get("evidence")]
            )
        )
        existing.update(row)
        existing.update(
            id=canonical, legacy_ids=aliases, versions=versions, evidence_variants=evidence
        )
        if versions:
            existing["image"] = versions[-1]["path"]
    return sorted(output, key=lambda row: chapter_order(row.get("chapter", "")))


def normalize(data):
    for character in data.get("characters", {}).values():
        character["states"] = consolidate(character.get("states", []))
    return data


def find(rows, sid):
    return next(
        (
            row
            for row in rows
            if not row.get("deleted_at") and (row["id"] == sid or sid in row.get("legacy_ids", []))
        ),
        None,
    )


def migrate():
    from sqlalchemy import select

    from comic_api import database as db

    if not db.enabled():
        return
    with db.session() as session:
        for row in session.scalars(
            select(db.Document).where(
                db.Document.key.like("library:%"), db.Document.deleted_at.is_(None)
            )
        ):
            updated = normalize(copy.deepcopy(row.value))
            if updated != row.value:
                row.value = updated


def upsert_extracted(rows, character_id, value, evidence, offset):
    import hashlib

    def normalized(text):
        return re.sub(r"\s+", "", str(text or ""))

    candidate = {
        "name": str(value.get("name", "未命名状态")),
        "description": str(value.get("description", "")),
        "chapter": str(value.get("chapter", "")),
        "scene_details": {
            key: str(detail)[:1200] for key, detail in (value.get("scene_details") or {}).items()
        }
        if isinstance(value.get("scene_details"), dict)
        else {},
    }
    old = next(
        (
            row
            for row in rows
            if state_key(row) == state_key(candidate)
            or (
                chapter_order(row.get("chapter", "")) == chapter_order(candidate["chapter"])
                and len(normalized(evidence)) >= 10
                and len(normalized(row.get("evidence", ""))) >= 10
                and (
                    normalized(evidence) in normalized(row.get("evidence", ""))
                    or normalized(row.get("evidence", "")) in normalized(evidence)
                )
            )
            or normalized(evidence)
            in [
                normalized(row.get("evidence", "")),
                *[normalized(v) for v in row.get("evidence_variants", [])],
            ]
        ),
        None,
    )
    if old is not None:
        if old.get("deleted_at"):
            return old
        if not old.get("manually_edited") and old.get("source") == "extracted":
            if old.get("image") and old.get("description") != candidate["description"]:
                old["needs_regeneration"] = True
            old.update(candidate)
        old.update(stale=False, offset=offset)
        old["evidence_variants"] = list(
            dict.fromkeys(old.get("evidence_variants", []) + [evidence])
        )
        return old
    candidate.update(
        id=hashlib.sha256((character_id + evidence).encode()).hexdigest()[:12],
        evidence=evidence,
        offset=offset,
        source="extracted",
        needs_review=True,
    )
    rows.append(candidate)
    return candidate


def locked(fn):
    from functools import wraps

    from comic_api.task_queue import LOCK

    @wraps(fn)
    def wrapped(*args, **kwargs):
        with LOCK:
            return fn(*args, **kwargs)

    return wrapped


def save_library(key, data):
    """Preserve edits made while a long generation held an older library snapshot."""
    from comic_api import database as db
    from comic_api.task_queue import LOCK

    fields = (
        "name",
        "description",
        "chapter",
        "evidence",
        "source",
        "manually_edited",
        "edited_at",
        "scene_details",
        "scene_details_manual",
        "scene_details_source",
        "scene_plan",
        "previous_clothing",
        "pose_gallery_id",
        "pose_gallery_hint",
    )
    with LOCK:
        value = copy.deepcopy(data)
        current = db.get(key) or {}
        for cid, old in current.get("characters", {}).items():
            rows = (
                value.setdefault("characters", {})
                .setdefault(cid, {"states": []})
                .setdefault("states", [])
            )
            for latest in old.get("states", []):
                if not latest.get("edited_at"):
                    continue
                incoming = next((a for a in rows if a["id"] == latest["id"]), None)
                if incoming is None:
                    rows.append(copy.deepcopy(latest))
                elif latest.get("edited_at", 0) > incoming.get("edited_at", 0):
                    for field in fields:
                        if field in latest:
                            incoming[field] = copy.deepcopy(latest[field])
                    incoming["needs_regeneration"] = bool(incoming.get("image"))
        db.save(key, normalize(value))
