"""Book -> source chapters -> independent chapter projects.

Books keep the full source and shared cast. Production work never writes a
whole-book 25-cell outline into the chapter storyboard slots.
"""

import copy
import hashlib
import json
from pathlib import Path

from . import settings as config
from .long_novel import Runner, fingerprint
from .models import Character, Project, Shot, _now
from .textutil import chapter_markers, chunk_with_offsets, normalize_novel

VERSION = 1
ASSET_FIELDS = (
    "design",
    "keywords",
    "hard_features",
    "creative_brief",
    "feature_overrides",
    "identity_tag",
    "main_visual",
    "face_source",
    "face_source_updated_at",
    "face_ref",
    "views",
    "view_quality",
    "pose_sheet",
    "top_view",
    "top_source",
    "top_skeleton",
    "triple_view",
    "extra_looks",
    "design_status",
    "image_status",
    "pose_status",
    "top_status",
)


def should_split(project):
    if project.project_kind == "chapter" or project.book_id:
        return False
    text = normalize_novel(project.novel_text)
    return (
        project.project_kind == "book"
        or len(chapter_markers(text)) > 1
        or len(text) > config.CHAPTER_SINGLE_MAX_CHARS
    )


def path_for(pid):
    return Path(config.PROJECT_DIR) / (pid + ".json")


def root_book(project):
    return Project.load(path_for(project.book_id)) if project.book_id else project


def chapter_spans(text, proposed=None):
    """Non-overlapping spans cover all normalized source, including the preface."""
    text = normalize_novel(text)
    points = {
        offset: title
        for offset, title in (proposed if proposed is not None else chapter_markers(text))
    }
    if text and 0 not in points:
        points[0] = "卷首" if points else "第一章"
    starts = sorted(offset for offset in points if 0 <= offset < len(text))
    spans = []
    for ordinal, start in enumerate(starts):
        end = starts[ordinal + 1] if ordinal + 1 < len(starts) else len(text)
        if text[start:end].strip():
            spans.append(
                {"title": points[start], "start": start, "end": end, "source_chapter": ordinal + 1}
            )
    return spans


def make_units(text, spans):
    """Long source chapters may have several production units; no text is lost."""
    units = []
    for span in spans:
        start, end = span["start"], span["end"]
        chunks = chunk_with_offsets(text[start:end], config.CHAPTER_PRODUCTION_MAX_CHARS, 0)
        # Exact offsets must remain relative to the untrimmed parent slice.
        leading = len(text[start:end]) - len(text[start:end].lstrip())
        for part, (offset, chunk) in enumerate(chunks, start=1):
            a = start + leading + offset
            b = a + len(chunk)
            # Assign whitespace to adjacent units so source coverage is exact.
            if part == 1:
                a = start
            if part == len(chunks):
                b = end
            title = span["title"] + (f" · 制作单元{part}/{len(chunks)}" if len(chunks) > 1 else "")
            units.append(
                {
                    **span,
                    "title": title,
                    "source_title": span["title"],
                    "start": a,
                    "end": b,
                    "part": part,
                    "parts": len(chunks),
                }
            )
    return units


def propose_chapters(book, pipe):
    """No headings: ask for quoted source boundaries, not rewritten prose."""
    runner = Runner(
        book, pipe.text, "chapter-plan", progress=pipe._emit, cancelled=pipe._check_stop
    )

    def messages(chunk, index, total, prior):
        return [
            {
                "role": "system",
                "content": "你是长篇编辑。为没有明确章节标题的小说识别叙事单元起点。只返回JSON：starts:[{title,quote}]，summary。按时间、地点、核心事件变化分章，不要把每段都当一章。quote必须是原文逐字连续的20至100字，可唯一定位该起点；不要改写或返回完整正文。",
            },
            {"role": "user", "content": "前文摘要：" + prior + "\n本段原文：" + chunk},
        ]

    proposed = {0: "第一章"}
    for record in runner.iterate(messages):
        chunk = runner.text[record["start"] : record["end"]]
        for item in record["result"].get("starts", []):
            if not isinstance(item, dict):
                continue
            quote = str(item.get("quote", "")).strip()
            if 20 <= len(quote) <= 100 and chunk.count(quote) == 1:
                pos = record["start"] + chunk.find(quote)
                if pos >= config.CHAPTER_MIN_SOURCE_CHARS:
                    proposed[pos] = str(item.get("title") or "未命名章节")[:120]
    accepted = []
    for offset, title in sorted(proposed.items()):
        if not accepted or offset - accepted[-1][0] >= config.CHAPTER_MIN_SOURCE_CHARS:
            accepted.append((offset, title))
    return accepted


def prepare(book, pipe=None):
    text = normalize_novel(book.novel_text)
    if not text:
        raise ValueError("请先上传并保存小说")
    digest = hashlib.sha256(text.encode()).hexdigest()
    if book.project_kind == "book" and book.source_hash == digest and book.chapters:
        return [row for row in book.chapters if not row.get("deleted_at")]
    markers = chapter_markers(text)
    method = "source-headings"
    if not markers and len(text) > config.CHAPTER_SINGLE_MAX_CHARS:
        if pipe is None:
            raise ValueError("原文没有章节标题，需要文本模型识别叙事边界")
        markers = propose_chapters(book, pipe)
        method = "llm-source-boundaries"
        if len(markers) <= 1:
            book.settings["chapter_split_warning"] = (
                "没有识别出可靠的原文章节边界，已保留全文并分成制作单元，请核对章节清单"
            )
    spans = make_units(text, chapter_spans(text, markers))
    rows = []
    previous = {row["id"]: row for row in book.chapters}
    created_at = _now()
    for number, span in enumerate(spans, start=1):
        piece_hash = hashlib.sha256(text[span["start"] : span["end"]].encode()).hexdigest()
        cid = fingerprint(
            {"book": book.id, "start": span["start"], "end": span["end"], "hash": piece_hash}
        )[:16]
        pid = hashlib.sha256(("chapter:" + book.id + cid).encode()).hexdigest()[:10]
        timestamp = previous.get(cid, {}).get("created_at")
        if not timestamp and cid in previous and path_for(pid).is_file():
            timestamp = Project.load(path_for(pid)).created_at
        timestamp = timestamp or (book.created_at if cid in previous else created_at)
        rows.append(
            {
                **span,
                "id": cid,
                "number": number,
                "project_id": pid,
                "created_at": timestamp,
                "source_hash": digest,
                "text_hash": piece_hash,
                "chars": span["end"] - span["start"],
                "split_method": method,
            }
        )
    deleted = {row["id"]: row["deleted_at"] for row in book.chapters if row.get("deleted_at")}
    for row in rows:
        if row["id"] in deleted:
            row["deleted_at"] = deleted[row["id"]]
    book.project_kind = "book"
    book.source_hash = digest
    book.chapters = rows
    # Legacy outlines remain in their old project files; books expose chapters.
    book.continuous_cells = []
    book.visual_anchors = []
    book.continuous_storyboard = ""
    book.shots = []
    book.pages = []
    book.grid25_image = ""
    book.grid25_shots = []
    book.grid25_status = "待生成"
    book.output_dir = ""
    book.zip_path = ""

    book.refine_status = "待逐章精修"
    book.save()
    return [row for row in rows if not row.get("deleted_at")]


def baseline(character):
    return {field: fingerprint(getattr(character, field)) for field in ASSET_FIELDS}


def refresh_assets(child, book):
    looks = {c.id: c.active_look for c in child.characters}
    child.characters = [Character.from_dict(copy.deepcopy(c.to_dict())) for c in book.characters]
    for c in child.characters:
        c.active_look = looks.get(c.id, c.active_look)
    child.scenes = copy.deepcopy(book.scenes)
    # Book defaults apply until a chapter explicitly saves its own settings.
    if not child.settings.get("resolution_override") and "generation_resolution" in book.settings:
        child.settings["generation_resolution"] = copy.deepcopy(
            book.settings["generation_resolution"]
        )
    child.settings["book_asset_baseline"] = {c.id: baseline(c) for c in child.characters}
    for field in (
        "style",
        "style_detail",
        "style_id",
        "style_auto",
        "style_color_ids",
        "style_tone",
        "style_trigger",
        "render_mode",
    ):
        setattr(child, field, copy.deepcopy(getattr(book, field)))


def sync_assets(child):
    """Promote only changed canonical fields, never stale copies of other roles."""
    if not child.book_id or not path_for(child.book_id).exists():
        return
    book = Project.load(path_for(child.book_id))
    old = child.settings.get("book_asset_baseline", {})
    changed = False
    for c in child.characters:
        target = next((r for r in book.characters if r.id == c.id), None)
        if target is None:
            book.characters.append(Character.from_dict(c.to_dict()))
            changed = True
            continue
        for field in ASSET_FIELDS:
            if field in old.get(c.id, {}) and fingerprint(getattr(c, field)) != old[c.id][field]:
                value = copy.deepcopy(getattr(c, field))
                if isinstance(value, dict):
                    value = {**getattr(target, field), **value}
                setattr(target, field, value)
                changed = True
    child.settings["book_asset_baseline"] = {c.id: baseline(c) for c in child.characters}
    if changed:
        book.save()


def child_for(book, row):
    path = path_for(row["project_id"])
    if path.exists():
        child = Project.load(path)
    else:
        child = Project(
            id=row["project_id"],
            title=book.title + " · " + row["title"],
            novel_text=normalize_novel(book.novel_text)[row["start"] : row["end"]],
            project_kind="chapter",
            book_id=book.id,
            chapter_id=row["id"],
            source_start=row["start"],
            source_end=row["end"],
            source_hash=book.source_hash,
            chapter_no=str(row["number"]).zfill(2),
            chapter_title=row["title"],
            author=book.author,
            prompt_overrides=copy.deepcopy(book.prompt_overrides),
        )
    child.project_kind = "chapter"
    child.book_id = book.id
    child.chapter_id = row["id"]
    child.source_start = row["start"]
    child.source_end = row["end"]
    child.source_hash = book.source_hash
    child.settings["book_source_leading"] = len(child.novel_text) - len(child.novel_text.lstrip())
    refresh_assets(child, book)
    return child


def chapter_list(book):
    from comic_api import database

    rows = [row for row in book.chapters if not row.get("deleted_at")]
    documents = (
        database.get_many(["project:" + row["project_id"] for row in rows])
        if database.enabled()
        else {}
    )
    output = []
    for row in rows:
        data = documents.get("project:" + row["project_id"])
        if data is None and path_for(row["project_id"]).exists():
            data = json.loads(path_for(row["project_id"]).read_text(encoding="utf-8"))
        data = data or {}
        shots = data.get("shots", [])
        output.append(
            {
                **row,
                "created_at": row.get("created_at") or data.get("created_at") or book.created_at,
                "created_at_inferred": not bool(row.get("created_at") or data.get("created_at")),
                "refine_status": data.get("refine_status", "待精修"),
                "cells": len(data.get("continuous_cells", [])),
                "shots": len(shots),
                "done": sum(
                    s.get("status") == "已完成" and "模型未展开" not in s.get("review_note", "")
                    for s in shots
                ),
                "error": data.get("settings", {}).get("chapter_error", ""),
                "storyboard_outdated": bool(data.get("settings", {}).get("storyboard_outdated")),
                "has_export": bool(data.get("output_dir") and Path(data["output_dir"]).is_dir()),
            }
        )
    return output


def previous_context(book, index):
    if index <= 0:
        return str(book.summary or "")[: config.LONG_NOVEL_MEMORY_CHARS]
    active = [row for row in book.chapters if not row.get("deleted_at")]
    previous = active[index - 1]
    path = path_for(previous["project_id"])
    if not path.exists():
        source = normalize_novel(book.novel_text)
        return (
            "前章尚未精修，以下为前章末段原文："
            + source[max(previous["start"], previous["end"] - 1500) : previous["end"]]
            + "\n全书概述："
            + str(book.summary)
        )[: config.LONG_NOVEL_MEMORY_CHARS]
    child = Project.load(path)
    value = {
        "全书概述": book.summary,
        "前章": previous["title"],
        "前章摘要": child.core_task,
        "前章状态": child.refine_digest,
    }
    return json.dumps(value, ensure_ascii=False)[: config.LONG_NOVEL_MEMORY_CHARS]


def process(
    book,
    pipe,
    stage="refine",
    chapter_ids=None,
    force=False,
    export=True,
    *,
    collect_failures=False,
):
    with pipe._progress_window(0.0, 0.1):
        rows = prepare(book, pipe)
    if not book.characters or book.settings.get("global_cast_source_hash") != book.source_hash:
        pipe._emit("建立全书统一人物主档，覆盖全部章节", 0.1)
        with pipe._progress_window(0.1, 0.2):
            pipe.analyze_novel(book)
        book.settings["global_cast_source_hash"] = book.source_hash
        book.save()
    from .cast_registry import merge_rows

    canonical, conflicts = merge_rows([c.to_dict() for c in book.characters])
    book.characters = [Character.from_dict(row) for row in canonical]
    if conflicts:
        book.settings["cast_conflicts"] = conflicts
    book.save()
    if stage == "auto":
        missing = [c.id for c in book.characters if not c.is_extra and not c.has_reference()]
        if missing:
            pipe.generate_all_characters(book, only_ids=missing)
            book.save()
    selected = set(chapter_ids or [row["id"] for row in rows])
    if not selected.issubset({row["id"] for row in rows}):
        raise ValueError("章节不存在，请重新拆章")
    finished, failed = [], []
    continuity_blocked_by = None
    book.refine_status = "逐章处理中"
    book.save()
    for index, row in enumerate(rows):
        if row["id"] not in selected:
            continue
        if pipe._check_stop():
            book.refine_status = "已取消"
            book.save()
            raise RuntimeError("用户已取消，已完成章节已保存")
        child = child_for(book, row)
        if continuity_blocked_by is not None:
            reason = f"等待第 {continuity_blocked_by} 章完成精修"
            child.settings["chapter_error"] = reason
            child.save()
            failed.append({"id": row["id"], "name": row["title"], "error": reason})
            continue
        child.settings["book_context"] = previous_context(book, index)
        revision = fingerprint(
            {
                "text": child.novel_text,
                "context": child.settings["book_context"],
                "prompt": child.prompt_overrides,
                "model": str(getattr(pipe.text, "model", "")),
                "policy": "chapter-storyboard-v1",
            }
        )
        chapter_refined = False
        try:
            pipe._emit(
                f"第 {row['number']}/{len(rows)} 章：{row['title']} · {stage}",
                index / max(1, len(rows)),
            )
            with pipe._progress_window(
                0.3 + 0.7 * index / max(1, len(rows)), 0.7 / max(1, len(rows))
            ):
                rework = (force and stage == "refine") or child.refine_meta.get(
                    "chapter_revision"
                ) != revision
                if rework or not child.continuous_cells:
                    previous_cells = fingerprint(child.continuous_cells)
                    child.refine_status = "精修中"
                    child.save()
                    with pipe._progress_window(0.0, 0.55 if stage == "storyboard" else 1.0):
                        pipe.refine_novel(child)
                    child.refine_meta["chapter_revision"] = revision
                    if child.shots and previous_cells != fingerprint(child.continuous_cells):
                        child.settings["storyboard_outdated"] = True
                    child.save()
                chapter_refined = True
                if stage == "storyboard":
                    if child.settings.get("storyboard_outdated") and not force:
                        raise ValueError("故事板已更新，请打开本章确认重新展开分镜")
                    if force or not child.shots:
                        with pipe._progress_window(0.55, 0.45):
                            pipe.decompose_storyboard(child)
                        child.settings.pop("storyboard_outdated", None)
                        child.save()
                if stage == "auto":
                    pipe.auto_run(child, export=export)
                    if pipe._check_stop():
                        raise RuntimeError("用户已取消，已完成章节已保存")
            child.settings.pop("chapter_error", None)
            child.save()
            # New assets/designs may have been promoted during child processing.
            latest = Project.load(path_for(book.id))
            book.characters = latest.characters
            book.scenes = latest.scenes
            finished.append(
                {
                    "id": row["id"],
                    "project_id": child.id,
                    "cells": len(child.continuous_cells),
                    "shots": len(child.shots),
                }
            )
        except Exception as error:
            child.settings["chapter_error"] = str(error)[:1000]
            child.refine_status = "失败" if not child.continuous_cells else child.refine_status
            child.save()
            book.refine_status = "部分章节待重试"
            book.save()
            if not collect_failures or pipe._check_stop():
                raise RuntimeError(
                    f"第{row['number']}章「{row['title']}」处理失败，已完成章节保留：{error}"
                ) from error
            failed.append({"id": row["id"], "name": row["title"], "error": str(error)[:1000]})
            if not chapter_refined:
                continuity_blocked_by = row["number"]
    entries = chapter_list(book)
    book.refine_status = (
        "部分章节待重试"
        if failed
        else "逐章精修完成"
        if all(r["cells"] for r in entries)
        else "部分章节已完成"
    )
    book.refine_meta = {
        "scope": "book",
        "chapters": len(rows),
        "completed_chapters": sum(bool(r["cells"]) for r in entries),
    }
    book.save()
    return {
        "scope": "book",
        "message": f"已完成 {len(finished)}/{len(selected)} 个制作单元"
        + (f"，{len(failed)} 个待重试" if failed else ""),
        "book_id": book.id,
        "chapters": finished,
        "total_cells": sum(r["cells"] for r in entries),
        "failed_items": failed,
        "batch_counts": {"completed": len(finished), "failed": len(failed)},
    }


def refine_chapter(pipe, project):
    """Append source-grounded beats; never reduce an entire chapter to 25 cells."""
    runner = Runner(
        project, pipe.text, "chapter-refine", progress=pipe._emit, cancelled=pipe._check_stop
    )

    def messages(chunk, index, total, prior):
        context = str(project.settings.get("book_context", ""))[: config.LONG_NOVEL_MEMORY_CHARS]
        from .long_novel import roster

        selected = roster(project.characters, chunk, budget=1800)
        known = {c.name: c.id for c in project.characters}
        for entry in selected:
            entry["id"] = known.get(entry["name"], "")
        cast_context = json.dumps(selected, ensure_ascii=False)

        return [
            {
                "role": "system",
                "content": "你是漫画编剧，人物必须引用全书主档的规范姓名，相同人物的别名归到同一ID，服装和年龄阶段变化不创建新人物。按原文顺序提取当前章节的场景与叙事节拍。数量由情节决定，不固定25格，不把整章缩成概要，不补写原文没有的事件。只返回JSON：core_task,digest:{protagonist,goal,obstacle,turn,ending_state,tone,motifs:[]},continuity_summary,anchors:[{id,event,function,quote,characters:[],place,time,shot_hint}],cells:[{cell,beat_id,shot_type,subject_action,environment,light,emotion,function,characters:[],props:[],gaze,transition,quote}]。quote必须是本段原文逐字连续的10至60个字符，保留原文语言与专名。一个cell只包含一个可画的动作或反应，覆盖本段事件，不为了凑数复制。",
            },
            {
                "role": "user",
                "content": "作品："
                + project.title
                + "\n全书人物主档："
                + cast_context
                + "\n前章连续性："
                + context
                + "\n本章前文："
                + prior
                + "\n本段原文："
                + chunk,
            },
        ]

    records = list(runner.iterate(messages))
    anchors = []
    cells = []
    seen = set()
    warnings = []
    for record in records:
        data = record["result"]
        chunk = runner.text[record["start"] : record["end"]]
        anchor_ids = {}
        for row in data.get("anchors", []):
            value = dict(row)
            new_id = "A" + str(len(anchors) + 1)
            anchor_ids[str(row.get("id", ""))] = new_id
            value["id"] = new_id
            anchors.append(value)
        for row in data.get("cells", []):
            quote = str(row.get("quote", "")).strip()
            exact = bool(quote and chunk.count(quote) == 1)
            start = record["start"] + chunk.find(quote) if exact else None
            key = (start, quote, str(row.get("subject_action", "")))
            if exact and key in seen:
                continue
            seen.add(key)
            if not exact:
                warnings.append(f"故事板{len(cells) + 1}的引文需要核对")
            canonical_names = []
            character_ids = []
            for name in row.get("characters", []):
                matches = [
                    c
                    for c in project.characters
                    if c.id == name or c.name == name or name in c.aliases
                ]
                if len(matches) == 1:
                    canonical_names.append(matches[0].name)
                    character_ids.append(matches[0].id)
                else:
                    canonical_names.append(name)
                    warnings.append(f"人物「{name}」无法唯一匹配全书主档，请核对")
            identity_review = len(character_ids) != len(canonical_names)
            source_base = project.source_start + int(project.settings.get("book_source_leading", 0))
            cells.append(
                {
                    **row,
                    "characters": canonical_names,
                    "character_ids": character_ids,
                    "cell": len(cells) + 1,
                    "beat_id": anchor_ids.get(str(row.get("beat_id", "")), ""),
                    "source_start": start,
                    "source_end": start + len(quote) if exact else None,
                    "book_start": source_base + start if exact else None,
                    "book_end": source_base + start + len(quote) if exact else None,
                    "needs_review": not exact or identity_review,
                }
            )
    merged = {
        "core_task": str(records[0]["result"].get("core_task", "")) if records else "",
        "digest": {},
        "anchors": anchors,
        "cells": cells,
    }
    for record in records:
        merged["digest"].update({k: v for k, v in record["result"].get("digest", {}).items() if v})
    normalized_anchors, normalized_cells, digest = pipe._normalize_refine(
        merged, project, warnings, limit=None
    )
    for normalized, raw in zip(normalized_cells, cells):
        normalized.update(
            {
                k: raw.get(k)
                for k in (
                    "source_start",
                    "source_end",
                    "book_start",
                    "book_end",
                    "needs_review",
                    "character_ids",
                )
            }
        )
    if not normalized_cells:
        raise ValueError("本章未生成有效故事板，请检查模型结果并重试")
    project.core_task = merged["core_task"]
    project.refine_digest = digest
    project.visual_anchors = normalized_anchors
    project.continuous_cells = normalized_cells
    project.continuous_storyboard = "\n".join(
        f"{r['cell']}. {r['subject_action']}" for r in normalized_cells
    )
    project.refine_status = "已完成"
    project.refine_meta = {
        "scope": "chapter",
        "chars": len(runner.text),
        "chunks": len(records),
        "cells": len(normalized_cells),
        "warnings": warnings,
        "storyboard_policy": "dynamic",
    }
    project.shots = []
    project.pages = []
    project.grid25_image = ""
    project.grid25_shots = []
    project.grid25_status = "待生成"
    project.save()
    return {
        "scope": "chapter",
        "core_task": project.core_task,
        "digest": digest,
        "anchors": normalized_anchors,
        "cells": normalized_cells,
        "meta": project.refine_meta,
        "warnings": warnings,
    }


def ensure_storyboard_coverage(project):
    cells = project.continuous_cells
    allowed = {str(cell["cell"]): cell for cell in cells}
    by_id = {c.id: c for c in project.characters}
    for cell in cells:
        cell["characters"] = [
            by_id[n].name if n in by_id else n for n in cell.get("characters", [])
        ]
    for shot in project.shots:
        shot.characters = [by_id[n].name if n in by_id else n for n in shot.characters]
        shot.chapter_id = project.chapter_id
        shot.character_ids = [
            character.id
            for name in shot.characters
            if (character := project.find_character(name)) is not None
        ]
        if shot.storyboard_cell_id not in allowed:
            quote = shot.source_quote or shot.source_text
            matches = [
                str(cell["cell"])
                for cell in cells
                if quote
                and cell.get("quote")
                and (quote in cell["quote"] or cell["quote"] in quote)
            ]
            if len(matches) == 1:
                shot.storyboard_cell_id = matches[0]
    present = {shot.storyboard_cell_id for shot in project.shots}
    for cid, cell in allowed.items():
        if cid in present:
            continue
        project.shots.append(
            Shot(
                chapter_id=project.chapter_id,
                character_ids=list(cell.get("character_ids", [])),
                storyboard_cell_id=cid,
                shot_type=cell.get("shot_type", "中景"),
                characters=list(cell.get("characters", [])),
                description=cell.get("subject_action", "") + "；" + cell.get("environment", ""),
                source_text=cell.get("quote", ""),
                source_quote=cell.get("quote", ""),
                status="待完善",
                review_note="模型未展开此故事板节拍，已补入镜头，请先完善细节再出图",
            )
        )
    # Keep the source beat order while allowing several shots per beat.
    project.shots.sort(
        key=lambda shot: (
            int(shot.storyboard_cell_id) if shot.storyboard_cell_id.isdigit() else len(cells) + 1
        )
    )
