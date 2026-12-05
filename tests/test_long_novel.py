"""Large-input coverage, bounded context, replay and adaptive subdivision."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from comic_pipeline import long_novel, settings
from comic_pipeline.models import Character, Project
from comic_pipeline.pipeline import Pipeline
from comic_pipeline.textutil import chunk_with_offsets, normalize_novel, split_into_chunks


class Client:
    model = "fake-qwen"
    base_url = "http://test.invalid/v1"

    def __init__(self, fail_at=None, context_limit=None):
        self.calls = []
        self.fail_at = fail_at
        self.context_limit = context_limit

    def chat_json(self, messages, **kwargs):
        text = messages[-1]["content"]
        self.calls.append(text)
        if self.fail_at == len(self.calls):
            raise ConnectionError("temporary transport failure")
        if self.context_limit and len(text) > self.context_limit:
            raise ValueError("maximum context length exceeded")
        ending = "尾部人物陆遥" in text
        return {
            "summary": "结尾出现陆遥" if ending else "前文摘要",
            "plotline": "事件按顺序发生",
            "continuity_summary": "人物继续旅行，旧信尚未归还",
            "key_points": ["尾部人物陆遥"] if ending else [],
            "characters": [
                {"name": "陆遥", "gender": "男", "age": "三十岁", "appearance": "灰色外套"}
            ]
            if ending
            else [],
            "scenes": [],
        }


def messages(chunk, index, total, prior):
    return [
        {"role": "system", "content": "按段分析"},
        {"role": "user", "content": f"第{index}段\n前文：{prior}\n原文：{chunk}"},
    ]


class LongNovelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(settings, "PROJECT_DIR", Path(self.temp.name)),
            patch.object(settings, "LONG_NOVEL_CHUNK_SIZE", 7000),
            patch.object(settings, "LONG_NOVEL_OVERLAP", 300),
            patch.object(settings, "LONG_NOVEL_INPUT_CHARS", 24000),
            patch.object(settings, "LONG_NOVEL_MEMORY_CHARS", 3000),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_exact_offsets_and_size_for_repeated_unbroken_prose(self):
        source = normalize_novel(
            "第一章 起点\n" + ("重复段落。" * 9000) + "\n第二章 终点\n尾部人物陆遥"
        )
        chunks = chunk_with_offsets(source, 7000, 300)
        self.assertEqual(split_into_chunks(source, 7000, 300), [chunk for _, chunk in chunks])
        records = []
        for start, chunk in chunks:
            self.assertLessEqual(len(chunk), 7000)
            self.assertEqual(source[start : start + len(chunk)], chunk)
            records.append({"start": start, "end": start + len(chunk)})
        self.assertEqual(long_novel.covered_chars(records), len(source))
        self.assertTrue(chunks[-1][1].endswith("尾部人物陆遥"))
        with self.assertRaises(ValueError):
            chunk_with_offsets(source, 100, 100)

    def test_402182_characters_reach_tail_through_actual_pipeline(self):
        tail = "尾部人物陆遥"
        source = "甲" * (402182 - len(tail)) + tail
        project = Project(novel_text=source)
        client = Client()
        pipe = Pipeline(text_client=client, image_client=object())
        pipe._emit = lambda *args: None
        pipe.log = lambda *args: None
        pipe.analyze_novel(project)
        self.assertEqual(project.novel_text, source)
        self.assertIn("陆遥", [c.name for c in project.characters])
        self.assertTrue(any(tail in call for call in client.calls))
        run = long_novel.progress_for(project)[0]
        self.assertEqual(run["covered_chars"], 402182)
        self.assertEqual(run["coverage"], 1)
        self.assertGreater(run["completed_chunks"], 50)

    def test_transport_failure_stops_and_retry_reuses_prefix(self):
        project = Project(novel_text="甲" * 22000 + "尾部人物陆遥")
        client = Client(fail_at=3)
        first = long_novel.Runner(project, client, "index")
        with self.assertRaises(ConnectionError):
            list(first.iterate(messages))
        self.assertEqual(len(first.records), 2)
        client.fail_at = None
        before = len(client.calls)
        resumed = long_novel.Runner(project, client, "index")
        records = list(resumed.iterate(messages))
        self.assertEqual(resumed.cache_hits, 2)
        self.assertEqual(len(client.calls) - before, len(records) - 2)
        self.assertEqual(long_novel.covered_chars(records), len(project.novel_text))

    def test_model_context_error_subdivides_without_losing_source(self):
        project = Project(novel_text="乙" * 16000)
        client = Client(context_limit=2200)
        runner = long_novel.Runner(project, client, "adaptive")
        rows = list(runner.iterate(messages))
        self.assertGreater(len(rows), 8)
        self.assertEqual(long_novel.covered_chars(rows), 16000)
        self.assertTrue(all(r["end"] - r["start"] < 2200 for r in rows))

    def test_cancel_preserves_completed_segment(self):
        project = Project(novel_text="甲" * 18000)
        cancelled = [False]
        runner = long_novel.Runner(project, Client(), "cancel", cancelled=lambda: cancelled[0])
        iterator = runner.iterate(messages)
        next(iterator)
        cancelled[0] = True
        with self.assertRaises(long_novel.LongNovelCancelled):
            next(iterator)
        saved = long_novel.progress_for(project)[0]
        self.assertEqual(saved["status"], "cancelled")
        self.assertGreater(saved["covered_chars"], 0)

    def test_changed_source_does_not_reuse_stale_checkpoints(self):
        project = Project(novel_text="甲" * 7500)
        client = Client()
        list(long_novel.Runner(project, client, "index").iterate(messages))
        project.novel_text += "结尾新增人物"
        second = long_novel.Runner(project, client, "index")
        list(second.iterate(messages))
        self.assertEqual(second.cache_hits, 0)

    def test_memory_and_roster_have_budgets_with_late_character_retrieval(self):
        people = [Character(name=f"人物{i}", identity="身份" * 300) for i in range(200)]
        selected = long_novel.roster(people, "人物199归来", budget=1000)
        self.assertEqual(selected[0]["name"], "人物199")
        self.assertLessEqual(len(json.dumps(selected, ensure_ascii=False)), 1000)
        records = [
            {
                "result": {
                    "continuity_summary": "剧情" * 5000,
                    "characters": [c.to_dict() for c in people],
                }
            }
        ]
        self.assertLessEqual(len(long_novel.memory(records, "人物199归来", 1200)), 1200)

    def test_hierarchical_merge_never_sends_all_results(self):
        project = Project(novel_text="测试小说")
        client = Client()
        runner = long_novel.Runner(project, client, "merge")
        groups = []

        def merge_prompt(group):
            groups.append(len(group))
            return [{"role": "user", "content": json.dumps(group, ensure_ascii=False)}]

        result = runner.reduce(
            [{"summary": str(i) * 200} for i in range(61)],
            merge_prompt,
            long_novel.overview_compact,
        )
        self.assertIsInstance(result, dict)
        self.assertLessEqual(max(groups), 4)
        self.assertTrue(all(len(call) < settings.LONG_NOVEL_INPUT_CHARS for call in client.calls))

    def test_adaptive_retry_reuses_successful_subdivision_results(self):
        project = Project(novel_text="乙" * 15000)
        client = Client(context_limit=2200)
        runner = long_novel.Runner(project, client, "adaptive-resume")
        first = list(runner.iterate(messages))
        before = len(client.calls)
        resumed = long_novel.Runner(project, client, "adaptive-resume")
        second = list(resumed.iterate(messages))
        self.assertEqual(len(client.calls), before)
        self.assertEqual(resumed.cache_hits, len(first))
        self.assertEqual(len(first), len(second))

    def test_chapter_refinement_preserves_all_source_beats_without_25_cell_cap(self):
        class RefineClient(Client):
            def chat_json(self, messages, **kwargs):
                self.calls.append(messages[-1]["content"])
                return {
                    "core_task": "主角追查旧信，最后找到真相",
                    "digest": {
                        "protagonist": "主角",
                        "goal": "找信",
                        "turn": "找到信",
                        "ending_state": "真相揭开",
                    },
                    "continuity_summary": "主角持续追查旧信",
                    "anchors": [
                        {
                            "id": "A1",
                            "event": "追查旧信",
                            "quote": "原文依据",
                            "characters": ["主角"],
                        }
                    ],
                    "cells": [
                        {
                            "cell": i + 1,
                            "beat_id": str(i + 1),
                            "shot_type": "中景",
                            "subject_action": "追查旧信" + str(i),
                            "characters": ["主角"],
                            "quote": "原文依据",
                        }
                        for i in range(25)
                    ],
                }

        source = "原文依据。" * 5000 + "尾部人物陆遥"
        project = Project(novel_text=source, project_kind="chapter")
        client = RefineClient()
        pipe = Pipeline(text_client=client, image_client=object())
        pipe._emit = lambda *args: None
        pipe.log = lambda *args: None
        result = pipe.refine_novel(project)
        self.assertEqual(project.novel_text, source)
        self.assertEqual(result["meta"]["chars"], len(normalize_novel(source)))
        self.assertGreater(len(result["cells"]), 25)
        self.assertTrue(any("尾部人物陆遥" in call for call in client.calls))
        self.assertTrue(all(len(call) < settings.LONG_NOVEL_INPUT_CHARS for call in client.calls))

    def test_malformed_cached_response_is_not_reused_forever(self):
        project = Project(novel_text="甲" * 4000)
        client = Client()
        runner = long_novel.Runner(project, client, "analysis")
        list(runner.iterate(messages))
        cache = next((runner.root / "calls").glob("*.json"))
        saved = json.loads(cache.read_text(encoding="utf-8"))
        saved["result"] = {"summary": "格式损坏", "characters": "invalid"}
        cache.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        before = len(client.calls)
        resumed = long_novel.Runner(project, client, "analysis")
        list(resumed.iterate(messages))
        self.assertEqual(client.calls.__len__(), before + 1)
        self.assertEqual(resumed.cache_hits, 0)

    def test_chapter_label_uses_new_content_not_overlap(self):
        source = "第一章 开始\n" + "甲" * 6200 + "\n第二章 相逢\n" + "乙" * 7000
        project = Project(novel_text=source)
        runner = long_novel.Runner(project, Client(), "chapter-labels")
        records = list(runner.iterate(messages))
        self.assertEqual(records[0]["chapter"], "第一章 开始")
        self.assertEqual(records[1]["chapter"], "第二章 相逢")
