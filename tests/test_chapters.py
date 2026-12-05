import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_pipeline import chapters, settings
from comic_pipeline.cast_registry import merge_rows
from comic_pipeline.long_novel import covered_chars
from comic_pipeline.models import Character, Project, Shot
from comic_pipeline.pipeline import Pipeline
from comic_pipeline.textutil import normalize_novel


class ChapterClient:
    model = "chapter-test"
    base_url = "http://test.invalid"

    def __init__(self, fail_second=False):
        self.calls = []
        self.fail_second = fail_second

    def chat_json(self, messages, **kwargs):
        content = messages[-1]["content"]
        source = content.split("本段原文：")[-1]
        self.calls.append(source)
        if self.fail_second and "第二章" in source:
            raise ConnectionError("second chapter interrupted")
        quote = "林晚穿着白色外套走进车站，拿出旧信核对日期。"
        return {
            "core_task": "核对旧信",
            "digest": {"protagonist": "林晚", "ending_state": "仍持有旧信"},
            "continuity_summary": "林晚持有旧信",
            "anchors": [{"id": "A1", "event": "核对旧信", "quote": quote}],
            "cells": [
                {
                    "cell": i + 1,
                    "beat_id": "A1",
                    "shot_type": "中景",
                    "subject_action": "动作" + str(i),
                    "environment": "车站",
                    "characters": ["阿晚"],
                    "quote": quote,
                }
                for i in range(35)
            ],
        }


class ChapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(settings, "PROJECT_DIR", Path(self.temp.name))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def book(self):
        quote = "林晚穿着白色外套走进车站，拿出旧信核对日期。"
        source = "第一章 来信\n" + quote + "\n第二章 车站\n" + quote
        book = Project(
            novel_text=source, characters=[Character(name="林晚", aliases=["阿晚"], gender="女")]
        )
        chapters.prepare(book)
        book.settings["global_cast_source_hash"] = book.source_hash
        book.save()
        return book

    def pipe(self, client):
        pipe = Pipeline(text_client=client, image_client=object())
        pipe._emit = lambda *args: None
        pipe.log = lambda *args: None
        return pipe

    def test_chapter_boundaries_cover_preface_and_long_units(self):
        text = normalize_novel(
            "卷首说明\n第一章 开始\n" + "甲" * 18000 + "\n第二章 结尾\n" + "乙" * 8000
        )
        units = chapters.make_units(text, chapters.chapter_spans(text))
        self.assertEqual(units[0]["start"], 0)
        self.assertEqual(units[-1]["end"], len(text))
        self.assertEqual(covered_chars(units), len(text))
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(units, units[1:])))
        self.assertTrue(any(row["parts"] > 1 for row in units))

    def test_book_refines_independent_chapters_not_one_25_cell_outline(self):
        book = self.book()
        person_id = book.characters[0].id
        result = chapters.process(book, self.pipe(ChapterClient()))
        self.assertEqual(result["scope"], "book")
        self.assertEqual(result["total_cells"], 70)
        self.assertEqual(book.continuous_cells, [])
        children = [Project.load(chapters.path_for(row["project_id"])) for row in book.chapters]
        self.assertNotEqual(children[0].id, children[1].id)
        self.assertTrue(all(len(child.continuous_cells) == 35 for child in children))
        self.assertTrue(all(child.characters[0].id == person_id for child in children))
        self.assertEqual(children[0].continuous_cells[0]["characters"], ["林晚"])
        self.assertEqual(children[0].continuous_cells[0]["character_ids"], [person_id])

    def test_failed_second_chapter_retries_without_repeating_first(self):
        book = self.book()
        client = ChapterClient(fail_second=True)
        pipe = self.pipe(client)
        with self.assertRaises(RuntimeError):
            chapters.process(book, pipe)
        first = Project.load(chapters.path_for(book.chapters[0]["project_id"]))
        self.assertEqual(len(first.continuous_cells), 35)
        before = len(client.calls)
        client.fail_second = False
        chapters.process(book, pipe)
        self.assertEqual(len(client.calls) - before, 1)
        self.assertEqual(len(chapters.chapter_list(book)), 2)

    def test_shared_assets_do_not_overwrite_another_stale_chapter_copy(self):
        book = self.book()
        book.characters.append(Character(name="沈墨"))
        book.save()
        one = chapters.child_for(book, book.chapters[0])
        one.save()
        two = chapters.child_for(book, book.chapters[1])
        two.save()
        one.characters[0].face_source = "new-face.png"
        one.save()
        two.characters[1].main_visual = "new-main.png"
        two.save()
        saved = Project.load(chapters.path_for(book.id))
        self.assertEqual(saved.characters[0].face_source, "new-face.png")
        self.assertEqual(saved.characters[1].main_visual, "new-main.png")
        self.assertEqual(one.characters[0].id, two.characters[0].id)

    def test_alias_dedup_is_global_and_conflicts_are_not_forced(self):
        rows, conflicts = merge_rows(
            [
                {"id": "stable", "name": "阿晚", "aliases": [], "gender": "女"},
                {"name": "林晚", "aliases": ["阿晚"], "gender": "女"},
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "stable")
        self.assertEqual(rows[0]["name"], "林晚")
        distinct, conflicts = merge_rows(
            [{"name": "林晚", "gender": "女"}, {"name": "林晚", "gender": "男"}]
        )
        self.assertEqual(len(distinct), 2)
        self.assertTrue(conflicts)
        generic, _ = merge_rows(
            [{"name": "林晚", "aliases": ["姐姐"]}, {"name": "李雨", "aliases": ["姐姐"]}]
        )
        self.assertEqual(len(generic), 2)

    def test_omitted_storyboard_beats_are_explicitly_added_for_review(self):
        project = Project(
            project_kind="chapter",
            chapter_id="c1",
            characters=[Character(name="林晚")],
            continuous_cells=[
                {
                    "cell": i + 1,
                    "subject_action": "动作" + str(i),
                    "quote": "原文" + str(i),
                    "characters": ["林晚"],
                }
                for i in range(35)
            ],
            shots=[Shot(storyboard_cell_id="1", characters=["林晚"])],
        )
        chapters.ensure_storyboard_coverage(project)
        self.assertEqual(len({shot.storyboard_cell_id for shot in project.shots}), 35)
        self.assertTrue(all(shot.chapter_id == "c1" for shot in project.shots))
        self.assertTrue(any(shot.review_note for shot in project.shots))
