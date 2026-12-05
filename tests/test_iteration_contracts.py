import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from comic_api import book_api, task_queue
from comic_api import database as db
from comic_pipeline import chapters, character_assets, export_results, long_novel, settings
from comic_pipeline.models import Character, Project
from comic_pipeline.textutil import parse_json_block


class IterationContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = os.environ.get("DATABASE_URL")
        self.project_dir = settings.PROJECT_DIR
        settings.PROJECT_DIR = self.root / "projects"
        os.environ["DATABASE_URL"] = "sqlite:///" + str(self.root / "db.sqlite")
        db._engine = db._sessions = None
        command.upgrade(Config("alembic.ini"), "head")
        task_queue.ITEMS.clear()

    def tearDown(self):
        db.engine().dispose()
        db._engine = db._sessions = None
        settings.PROJECT_DIR = self.project_dir
        task_queue.ITEMS.clear()
        if self.env is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.env
        self.tmp.cleanup()

    def test_json_repair_preserves_unicode_and_checks_root_type(self):
        text = "```json\n{characters: [{'name': '林青', 'states': [],}], events: []}\n```"
        self.assertEqual(parse_json_block(text)["characters"][0]["name"], "林青")
        self.assertIsNone(parse_json_block("正常文字，并没有JSON"))
        self.assertIsNone(parse_json_block("[1,2]", expect="object"))
        self.assertFalse(long_novel.valid_result(parse_json_block("{other: 1}"), "index"))

    def test_invalid_json_subdivides_and_covers_every_source_character(self):
        source = "林青穿着灰色外套沿街步行。" * 100
        client = Mock(model="test", base_url="http://test")
        client.chat_json.side_effect = lambda messages, **kw: (
            None if len(messages[0]["content"]) > 500 else {"characters": []}
        )
        project = Project(novel_text=source)
        with (
            patch.object(settings, "LONG_NOVEL_CHUNK_SIZE", 1200),
            patch.object(settings, "LONG_NOVEL_MIN_CHUNK", 128),
            patch.object(settings, "LONG_NOVEL_OVERLAP", 0),
        ):
            runner = long_novel.Runner(project, client, "index")
            rows = list(runner.iterate(lambda chunk, *args: [{"role": "user", "content": chunk}]))
        self.assertGreater(len(rows), 2)
        self.assertEqual(long_novel.covered_chars(rows), len(source))
        before = client.chat_json.call_count
        with (
            patch.object(settings, "LONG_NOVEL_CHUNK_SIZE", 1200),
            patch.object(settings, "LONG_NOVEL_MIN_CHUNK", 128),
            patch.object(settings, "LONG_NOVEL_OVERLAP", 0),
        ):
            list(
                long_novel.Runner(project, client, "index").iterate(
                    lambda chunk, *args: [{"role": "user", "content": chunk}]
                )
            )
        self.assertEqual(client.chat_json.call_count, before)

    def test_evidence_is_exact_after_whitespace_alignment(self):
        source = "林青穿着灰色\n外套走进车站。"
        start, end = long_novel.locate_evidence(source, "林青穿着灰色外套走进车站。")
        self.assertEqual(source[start:end], source)
        self.assertIsNone(long_novel.locate_evidence(source, "林青穿红裙走进车站。"))

    def test_chapter_soft_delete_survives_identification_and_rejects_access(self):
        book = Project(
            title="测试作品", novel_text="第一章 开始\n林青走进车站。\n第二章 结束\n林青回到家中。"
        )
        chapters.prepare(book)
        row = book.chapters[0]
        child = chapters.child_for(book, row)
        child.save()
        state = SimpleNamespace(get_project=lambda: book, set_project=lambda p: None)
        app = FastAPI()
        book_api.install(app, state, Mock(), Mock(), Mock())
        client = TestClient(app)
        response = client.post("/api/book/chapter/delete", json={"chapter_id": row["id"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(chapters.path_for(child.id).exists())
        self.assertEqual(len(chapters.prepare(book)), 1)
        self.assertEqual(len(chapters.chapter_list(book)), 1)
        self.assertEqual(client.get("/api/book/chapter/" + row["id"]).status_code, 404)
        with db.session() as session:
            saved = session.get(db.ChapterRecord, row["id"])
            self.assertIsNotNone(saved.deleted_at)
            self.assertFalse(saved.active)
        with patch.object(task_queue, "busy", return_value=True):
            response = client.post(
                "/api/book/chapter/delete", json={"chapter_id": book.chapters[1]["id"]}
            )
            self.assertEqual(response.status_code, 409)

    def test_export_list_is_project_scoped_and_chronological(self):
        for index, pid in enumerate(("first", "second")):
            folder = self.root / ("export" + str(index))
            (folder / "09_清单").mkdir(parents=True)
            (folder / "09_清单/导出清单.json").write_text(
                json.dumps({"工程id": pid}), encoding="utf-8"
            )
            (folder / "reader.pdf").write_bytes(b"pdf")
            (self.root / (folder.name + ".zip")).write_bytes(b"zip")
        rows = export_results.scan(self.root, project_ids={"first"})
        self.assertEqual({r["group"] for r in rows}, {"export0"})
        self.assertEqual({r["kind"] for r in rows}, {"pdf", "zip"})

    def test_missing_character_assets_preserve_finished_files(self):
        paths = []
        for n in range(3):
            path = self.root / (str(n) + ".png")
            path.write_bytes(b"asset")
            paths.append(str(path))
        c = Character(
            name="林青",
            design="现有人设",
            main_visual=paths[0],
            face_ref=paths[1],
            pose_sheet=paths[2],
        )
        pipe = Mock()
        pipe._check_stop.return_value = False
        character_assets.fill_missing(pipe, Project(), c)
        pipe.generate_character_main_visual.assert_not_called()
        pipe.generate_character_pose_sheet.assert_not_called()
        pipe.generate_character_three_view.assert_called_once()
        self.assertEqual(c.main_visual, paths[0])

    def test_visual_identity_is_repeatable_without_rewriting_source(self):
        c = Character(name="林青")
        character_assets.creative_identity(c)
        saved = json.loads(json.dumps(c.hard_features))
        character_assets.creative_identity(c)
        self.assertEqual(c.hard_features, saved)
        source = Character(name="叶宁", appearance="圆脸，黑色短发")
        character_assets.creative_identity(source)
        self.assertFalse(source.hard_features)

    def test_reference_paths_do_not_create_duplicate_people(self):
        from comic_pipeline.cast_registry import merge_rows

        rows, conflicts = merge_rows(
            [
                {"name": "林青", "gender": "女", "main_visual": "one.png"},
                {"name": "林青", "gender": "女", "main_visual": "two.png"},
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertFalse(conflicts)

    def test_state_generation_prompt_preserves_action_and_scene(self):
        from comic_pipeline.state_assets import state_prompt

        project = Project(style="写实3D数字人")
        character = Character(name="林青", gender="女", age="28岁")
        description = "密云度假村年会，灰色呢料短裙、棕色长靴、白色短身羽绒服、粉色毛衣和黑色连裤袜。弯腰整理鞋子。"
        prompt = state_prompt(project, character, {"description": description, "chapter": "年会"})
        self.assertIn(description, prompt)
        self.assertIn("只生成一张完整的单镜头", prompt)
        self.assertNotIn("正面站立", prompt)

    def test_book_auto_run_processes_chapters_instead_of_compressing_book(self):
        from comic_pipeline.pipeline import Pipeline

        book = Project(project_kind="book", novel_text="原文" * 100)
        pipe = Pipeline(text_client=object(), image_client=object())
        pipe._emit = lambda *args: None
        with patch("comic_pipeline.chapters.process") as process:
            self.assertIs(pipe.auto_run(book, export=False), book)
        process.assert_called_once_with(book, pipe, "auto", export=False)

    def test_retry_reuses_original_task_id_and_preserves_attempt(self):
        project = Project()
        project.save()
        app = FastAPI()
        state = SimpleNamespace(get_project=lambda: project)
        task_queue.install(app, state)
        jid = task_queue.enqueue("/test", {}, project.id)
        task_queue.finish(jid, error="temporary failure")
        response = TestClient(app).post("/api/jobs/" + jid + "/retry", json={})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["job_id"], jid)
        self.assertEqual(len(task_queue.ITEMS), 1)
        self.assertEqual(task_queue.ITEMS[jid]["retry_count"], 1)
        self.assertEqual(task_queue.ITEMS[jid]["attempts"][0]["error"], "temporary failure")

    def test_comfy_queue_wait_is_not_execution_timeout_and_never_interrupts_others(self):
        from comic_pipeline.comfy_queue import wait_for_prompt

        session = Mock()
        calls = [0]

        def get(url, **kwargs):
            response = Mock()
            if "/history/" in url:
                calls[0] += 1
                response.json.return_value = {"mine": {"outputs": {}}} if calls[0] >= 3 else {}
            else:
                response.json.return_value = {
                    "queue_running": [[1, "someone-else"]],
                    "queue_pending": [[2, "mine"]],
                }
            return response

        session.get.side_effect = get
        clock = [0.0]

        def sleep(_):
            clock[0] += 100

        with (
            patch("comic_pipeline.comfy_queue.time.monotonic", side_effect=lambda: clock[0]),
            patch("comic_pipeline.comfy_queue.time.sleep", side_effect=sleep),
        ):
            result = wait_for_prompt(session, "http://comfy", "mine", 1)
        self.assertIn("outputs", result)
        session.post.assert_not_called()

    def test_comfy_cancel_deletes_only_own_pending_prompt(self):
        from comic_pipeline.comfy_queue import wait_for_prompt

        session = Mock()

        def get(url, **kwargs):
            response = Mock()
            response.json.return_value = (
                {}
                if "/history/" in url
                else {"queue_running": [[1, "other"]], "queue_pending": [[2, "mine"]]}
            )
            return response

        session.get.side_effect = get
        with patch.object(task_queue, "cancellation_requested", return_value=True):
            with self.assertRaises(task_queue.Cancelled):
                wait_for_prompt(session, "http://comfy", "mine", 1)
        session.post.assert_called_once_with(
            "http://comfy/queue", json={"delete": ["mine"]}, headers={}, timeout=10
        )

    def test_character_master_age_overrides_inconsistent_default_design(self):
        character = Character.from_dict(
            {"name": "林青", "age": "16岁", "design": "17岁，黑色短发", "keywords": ["17岁少年"]}
        )
        self.assertEqual(character.age, "16岁")
        self.assertIn("16岁", character.design)
        self.assertNotIn("17岁", character.design)
        self.assertEqual(character.to_dict()["keywords"], ["16岁少年"])

    def test_vendored_handraw_catalog_is_available_and_user_disable_survives(self):
        from comic_pipeline import style_registry, stylelib

        self.assertTrue(stylelib.available())
        data = style_registry.read()
        rows = [r for r in data["styles"] if r.get("source") == "handraw-style"]
        self.assertEqual(len(rows), 372)
        self.assertTrue(Path(rows[0]["reference_image"]).is_file())
        chosen = rows[0]
        data["styles"][data["styles"].index(chosen)] = {**chosen, "enabled": False}
        db.save("style_catalog", data)
        self.assertFalse(
            next(r for r in style_registry.read()["styles"] if r["id"] == chosen["id"])["enabled"]
        )

    def test_state_duplicates_keep_one_id_and_all_image_versions(self):
        from comic_api import state_store

        rows = state_store.consolidate(
            [
                {
                    "id": "first",
                    "name": "同一服装",
                    "chapter": "01章",
                    "description": "穿灰色外套",
                    "image": "one.png",
                },
                {
                    "id": "second",
                    "name": "同一服装",
                    "chapter": "第一章",
                    "description": "穿灰色外套",
                    "image": "two.png",
                },
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "first")
        self.assertEqual(rows[0]["legacy_ids"], ["second"])
        self.assertEqual({v["path"] for v in rows[0]["versions"]}, {"one.png", "two.png"})
        self.assertIs(state_store.find(rows, "second"), rows[0])

    def test_state_chapter_sort_is_numeric_and_accepts_chinese_numbers(self):
        from comic_api import state_store

        chapters = ["第10章", "第02章", "01章", "第十一章", "第3章"]
        self.assertEqual(
            sorted(chapters, key=state_store.chapter_order),
            ["01章", "第02章", "第3章", "第10章", "第十一章"],
        )
        self.assertEqual(state_store.chapter_order("第一百零一章"), (101, 0))

    def test_deleted_state_is_not_restored_by_repeated_extraction(self):
        from comic_api import state_store

        state = {
            "id": "one",
            "name": "服装",
            "chapter": "第一章",
            "description": "灰色外套",
            "deleted_at": 1.0,
        }
        rows = state_store.consolidate([state, {**state, "id": "two", "deleted_at": 1.0}])
        self.assertIsNone(state_store.find(rows, "one"))
        self.assertEqual(rows[0]["deleted_at"], 1.0)

    def test_reextraction_updates_existing_id_and_preserves_manual_edit(self):
        from comic_api import state_store

        rows = [
            {
                "id": "stable",
                "name": "手工名称",
                "chapter": "第1章",
                "description": "手工指定的灰色外套",
                "evidence": "林青穿着灰色外套走进车站",
                "source": "extracted",
                "manually_edited": True,
                "image": "kept.png",
            }
        ]
        state_store.upsert_extracted(
            rows,
            "character",
            {"name": "新的自动名称", "chapter": "01章", "description": "灰色外套"},
            "林青穿着灰色外套走进车站",
            12,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "stable")
        self.assertEqual(rows[0]["description"], "手工指定的灰色外套")
        self.assertEqual(rows[0]["image"], "kept.png")

    def test_explicit_reset_keeps_source_settings_and_other_project_files(self):
        from comic_api.project_reset import reset_generated

        generated = self.root / "outputs" / "owned" / "image.png"
        generated.parent.mkdir(parents=True)
        generated.write_bytes(b"generated")
        shared = self.root / "data" / "characters" / "shared.png"
        shared.parent.mkdir(parents=True)
        shared.write_bytes(b"shared")
        original = Project(
            title="清空测试",
            novel_text="原文保留",
            characters=[Character(name="林青", main_visual=str(shared))],
            output_dir=str(generated.parent),
            settings={"generation_resolution": {"shot": {"preset": "draft"}}},
        )
        other = Project(
            title="另一个作品", characters=[Character(name="林青", main_visual=str(shared))]
        )
        original.save()
        other.save()
        db.save("library:" + original.id, {"characters": {}, "chunks": []})
        with (
            patch.object(settings, "DATA_DIR", self.root / "data"),
            patch.object(settings, "OUTPUT_ROOT", self.root / "outputs"),
        ):
            fresh = reset_generated(original)
        self.assertEqual(fresh.id, original.id)
        self.assertEqual(fresh.novel_text, "原文保留")
        self.assertEqual(fresh.characters, [])
        self.assertEqual(
            fresh.settings["generation_resolution"], original.settings["generation_resolution"]
        )
        self.assertIsNone(db.get("library:" + original.id))
        self.assertTrue(shared.exists())
        self.assertFalse(generated.exists())

    def test_scene_plan_uses_nearby_source_and_keeps_manual_pose(self):
        from comic_pipeline.scene_planning import compile_scene

        project = Project(
            novel_text="第一章 年会\n林青坐在休息区的椅子上，弯腰整理鞋带，窗外天色已暗。"
        )
        character = Character(name="林青", age="28岁")
        asset = {
            "name": "整理鞋子",
            "chapter": "01章",
            "description": "弯腰整理鞋子",
            "evidence": "林青坐在休息区的椅子上",
            "scene_details": {"pose": "坐在椅子上弯腰整理鞋带"},
            "scene_details_source": "manual",
        }
        client = Mock(model="local")
        client.chat_json.return_value = {
            "scene_details": {
                "location": "休息区椅子",
                "pose": "弯腰整理鞋子",
                "camera": "全身侧面",
            },
            "inferred_fields": ["camera"],
        }
        plan = compile_scene(project, character, asset, client)
        self.assertEqual(plan["scene_details"]["pose"], "坐在椅子上弯腰整理鞋带")
        self.assertIn("窗外天色已暗", client.chat_json.call_args.args[0][-1]["content"])
        compile_scene(project, character, asset, client)
        self.assertEqual(client.chat_json.call_count, 1)

    def test_visual_wording_changes_nails_not_toe_skin(self):
        from comic_pipeline.scene_planning import visual_text

        result = visual_text("脚趾染成金粉，穿灰色尼料短裙")
        self.assertIn("脚趾甲涂金粉色指甲油", result)
        self.assertIn("皮肤保持自然肤色", result)
        self.assertIn("呢料短裙", result)

    def test_character_reextract_is_idempotent_and_preserves_images(self):
        from comic_api.state_extraction import extract

        source = "第一章 年会\n林青穿灰色外套坐在椅子上整理鞋带。"
        project = Project(novel_text=source)
        character = Character(name="林青")
        client = Mock(model="local")
        client.chat_json.return_value = {
            "states": [
                {
                    "name": "整理鞋带",
                    "description": "坐在椅子上整理鞋带，穿灰色外套",
                    "evidence": "林青穿灰色外套坐在椅子上整理鞋带",
                    "scene_details": {"pose": "坐姿弯腰", "invalid": "discard"},
                }
            ]
        }
        data = {"characters": {}}
        save = Mock()
        extract(project, character, data, client, save, Mock(), lambda: False)
        rows = data["characters"][character.id]["states"]
        self.assertEqual(len(rows), 1)
        sid = rows[0]["id"]
        rows[0].update(image="kept.png", manually_edited=True, description="人工修订")
        extract(project, character, data, client, save, Mock(), lambda: False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], sid)
        self.assertEqual(rows[0]["image"], "kept.png")
        self.assertEqual(rows[0]["description"], "人工修订")
        self.assertNotIn("invalid", rows[0]["scene_details"])
        self.assertEqual(task_queue.resources_for("/api/character/states/extract"), ["text"])

    def test_single_scene_reextract_keeps_state_id_and_manual_pose(self):
        from comic_api.state_extraction import refresh_scene

        project = Project(novel_text="第一章\n林青穿灰色外套坐在车内。")
        character = Character(name="林青")
        asset = {
            "id": "stable",
            "name": "车内",
            "description": "坐在车内",
            "evidence": "林青穿灰色外套坐在车内",
            "image": "kept.png",
            "scene_details_source": "manual",
            "scene_details_manual": {"pose": "坐姿"},
        }
        client = Mock(model="local")
        client.chat_json.return_value = {
            "scene_details": {"location": "车后座", "pose": "坐在车内"},
            "inferred_fields": [],
        }
        refresh_scene(project, character, asset, client)
        self.assertEqual(asset["id"], "stable")
        self.assertEqual(asset["image"], "kept.png")
        self.assertEqual(asset["scene_details"]["pose"], "坐姿")
        self.assertTrue(asset["needs_regeneration"])

    def test_nested_source_quotes_do_not_duplicate_same_state(self):
        from comic_api.state_store import upsert_extracted

        rows = []
        upsert_extracted(
            rows,
            "c",
            {"name": "外套", "description": "灰色", "chapter": "01章"},
            "林青穿灰色外套坐在椅子上",
            10,
        )
        upsert_extracted(
            rows,
            "c",
            {"name": "椅子", "description": "灰色外套坐姿", "chapter": "第一章"},
            "穿灰色外套坐在椅子上",
            12,
        )
        self.assertEqual(len(rows), 1)

    def test_personal_state_policy_excludes_interaction_but_not_source_context(self):
        from comic_pipeline.state_policy import personal_state

        person = Character(name="林青")
        other = Character(name="陈明")
        cast = [person, other]
        self.assertFalse(
            personal_state({"description": "陈明搂着她的肩，她拿开陈明的手"}, person, cast)
        )
        self.assertFalse(personal_state({"description": "她推开对方，拿开他的手"}, person, cast))
        self.assertTrue(
            personal_state(
                {
                    "description": "穿灰色外套，坐姿整理鞋带",
                    "evidence": "陈明走进来，林青穿灰色外套坐着",
                },
                person,
                cast,
            )
        )
        self.assertFalse(
            personal_state({"scope": "interaction", "description": "灰色外套"}, person, cast)
        )
        self.assertTrue(
            personal_state(
                {"description": "穿灰色外套", "scene_details": {"props": "手袋"}}, person, cast
            )
        )

    def test_reextract_prunes_only_automatic_interactions(self):
        from comic_api.state_extraction import prune_interactions

        person, other = Character(name="林青"), Character(name="陈明")
        automatic = {
            "id": "auto",
            "description": "陈明搂着她的肩",
            "source": "extracted",
            "image": "kept.png",
        }
        manual = {
            "id": "manual",
            "description": "陈明搂着她的肩",
            "source": "extracted",
            "manually_edited": True,
        }
        solo = {"id": "solo", "description": "灰色外套", "source": "extracted"}
        data = {"characters": {person.id: {"states": [automatic, manual, solo]}}}
        self.assertEqual(prune_interactions(data, person, [person, other]), 1)
        self.assertTrue(automatic["deleted_at"])
        self.assertEqual(automatic["image"], "kept.png")
        self.assertNotIn("deleted_at", manual)
        self.assertNotIn("deleted_at", solo)

    def test_scene_plan_retries_ambiguous_gaze_and_keeps_one_frame(self):
        from comic_pipeline.scene_planning import compile_scene
        from comic_pipeline.state_assets import state_prompt

        character = Character(name="林青")
        project = Project(novel_text="林青穿灰色外套坐在窗边。", characters=[character])
        asset = {
            "description": "双眼半睁或微闭（旁白：心里很乱）",
            "evidence": "林青穿灰色外套坐在窗边。",
        }
        client = Mock(model="local")
        client.chat_json.side_effect = [
            {"scene_details": {"location": "窗边椅子", "pose": "坐姿", "gaze": "半睁或微闭"}},
            {
                "scene_details": {
                    "location": "窗边椅子",
                    "pose": "坐姿",
                    "gaze": "双眼微闭",
                    "clothing_details": "灰色外套",
                }
            },
        ]
        compile_scene(project, character, asset, client)
        self.assertEqual(client.chat_json.call_count, 2)
        prompt = state_prompt(project, character, asset)
        self.assertIn("双眼微闭", prompt)
        self.assertNotIn("半睁或微闭", prompt)
        self.assertNotIn("旁白", prompt)
        self.assertNotIn("林青穿灰色外套坐在窗边。", prompt)

    def test_invalid_scene_retry_does_not_replace_old_image_or_plan(self):
        from comic_pipeline.scene_planning import compile_scene

        person = Character(name="林青")
        project = Project(novel_text="林青坐着。", characters=[person])
        asset = {"description": "坐着", "image": "kept.png", "scene_plan": {"signature": "old"}}
        client = Mock(model="local")
        client.chat_json.return_value = {
            "scene_details": {"location": "车里或教室", "pose": "先站起再坐下"}
        }
        with self.assertRaisesRegex(ValueError, "歧义"):
            compile_scene(project, person, asset, client)
        self.assertEqual(asset["image"], "kept.png")
        self.assertEqual(asset["scene_plan"], {"signature": "old"})

    def test_sentence_preview_returns_draft_without_saving(self):
        from comic_api import library

        person = Character(name="林青")
        project = Project(characters=[person])
        state = Mock()
        state.get_project.return_value = project
        state.pipeline.return_value.text = Mock(model="local")
        app = FastAPI()
        library.install(
            app, state, lambda *a: "job", lambda jid, fn: fn(), lambda *a: None, lambda *a: None
        )
        with (
            patch(
                "comic_pipeline.scene_planning.compile_scene",
                return_value={"scene_details": {"pose": "坐姿", "location": "车后座"}},
            ) as planner,
            patch.object(db, "save") as save,
        ):
            response = TestClient(app).post(
                "/api/character/state/preview-details",
                json={
                    "character_id": person.id,
                    "instruction": "坐在车后座",
                    "draft": {"description": "灰色外套"},
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("job_id", response.json())
            self.assertIn("scene_details", response.json())
            self.assertEqual(planner.call_args.kwargs["instruction"], "坐在车后座")
            save.assert_not_called()
        self.assertEqual(task_queue.resources_for("/api/character/state"), ["io"])
        self.assertEqual(task_queue.resources_for("/api/character/state/preview-details"), ["text"])

    def test_chapter_shot_edit_keeps_multiple_character_references(self):
        from comic_pipeline.models import Shot

        shot = Shot(
            characters=["林青", "陈明"],
            character_ids=["a", "b"],
            image_path="kept.png",
            look_override={"林青": "state:one"},
            reference_paths=["a.png", "b.png"],
        )
        child = Project(shots=[shot])
        root = Project(chapters=[{"id": "chapter"}])
        state = Mock()
        state.get_project.return_value = root
        app = FastAPI()
        book_api.install(app, state, Mock(), Mock(), Mock())
        with (
            patch.object(chapters, "root_book", return_value=root),
            patch.object(chapters, "child_for", return_value=child),
            patch.object(Project, "save"),
        ):
            client = TestClient(app)
            response = client.post(
                "/api/book/chapter/shot/save",
                json={
                    "chapter_id": "chapter",
                    "shot_id": shot.id,
                    "details": {
                        "description": "二人在教室交谈",
                        "character_actions": {"林青": "拿起书本", "陈明": "站在讲台旁"},
                        "characters": ["替换人物"],
                    },
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(shot.characters, ["林青", "陈明"])
            self.assertEqual(shot.character_ids, ["a", "b"])
            self.assertEqual(shot.reference_paths, ["a.png", "b.png"])
            self.assertEqual(shot.look_override, {"林青": "state:one"})
            self.assertEqual(shot.image_path, "kept.png")
            bad = client.post(
                "/api/book/chapter/shot/save",
                json={
                    "chapter_id": "chapter",
                    "shot_id": shot.id,
                    "details": {"character_actions": {"不存在的人": "站立"}},
                },
            )
            self.assertEqual(bad.status_code, 400)
        self.assertEqual(task_queue.resources_for("/api/book/chapter/shot/save"), ["io"])

    def test_chapter_extraction_keeps_action_sequence_separate_from_frame(self):
        from comic_pipeline.models import Shot

        shot = Shot(
            characters=["林青", "陈明"],
            source_text="林青拿起书走向陈明，两人在讲台旁交谈。",
            image_path="kept.png",
        )
        child = Project(shots=[shot])
        root = Project(chapters=[{"id": "chapter", "title": "教室"}])
        state = Mock()
        state.get_project.return_value = root
        state.pipeline.return_value._check_stop.return_value = False
        state.pipeline.return_value.text.chat_json.return_value = {
            "action_beats": ["林青拿起书", "林青走向陈明", "两人在讲台旁交谈"],
            "action": "二人站在讲台旁交谈",
            "character_actions": {"林青": "手持书本", "陈明": "面对林青"},
        }
        app = FastAPI()
        book_api.install(app, state, lambda *a: "job", lambda jid, fn: fn(), Mock())
        with (
            patch.object(chapters, "root_book", return_value=root),
            patch.object(chapters, "child_for", return_value=child),
            patch.object(Project, "save"),
            patch.object(task_queue, "update"),
        ):
            response = TestClient(app).post(
                "/api/book/chapter/shot/extract", json={"chapter_id": "chapter", "shot_id": shot.id}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(shot.action_beats), 3)
        self.assertEqual(shot.action, "二人站在讲台旁交谈")
        self.assertEqual(shot.characters, ["林青", "陈明"])
        self.assertEqual(shot.image_path, "kept.png")

    def test_scene_explicit_pose_alternatives_are_resolved_automatically(self):
        from comic_pipeline.scene_planning import compile_scene

        person = Character(name="林青")
        project = Project(novel_text="林青穿礼服站在会场。", characters=[person])
        asset = {"description": "会场礼服", "image": "kept.png"}
        client = Mock(model="local")
        uncertain = {
            "scene_details": {"location": "会场", "pose": "站立或坐姿", "clothing_details": "礼服"}
        }
        client.chat_json.side_effect = [
            uncertain,
            uncertain,
            {
                "scene_details": {"location": "会场", "pose": "站立", "clothing_details": "礼服"},
                "render_summary": "一个人身穿礼服站在会场，双腿自然支撑躯干",
            },
        ]
        plan = compile_scene(project, person, asset, client)
        self.assertEqual(plan["scene_details"]["pose"], "站立")
        self.assertEqual(plan["auto_resolutions"][0]["before"], "站立或坐姿")
        self.assertEqual(asset["image"], "kept.png")

    def test_rear_view_uses_orientation_without_front_face_identity_instructions(self):
        from comic_pipeline.pipeline import _single_character_view_prompt

        person = Character(
            name="林青",
            age="28岁",
            hard_features={"face": "精致五官正对镜头", "hair": "黑色短发", "outfit": "灰色外套"},
        )
        rear = _single_character_view_prompt(Project(), person, "背面")
        self.assertIn("整体旋转180度", rear)
        self.assertIn("后脑", rear)
        self.assertIn("灰色外套", rear)
        self.assertNotIn("精致五官正对镜头", rear)
        self.assertNotIn("严格保持主视图的脸型", rear)
        side = _single_character_view_prompt(Project(), person, "侧面")
        self.assertIn("整体旋转90度", side)

    def test_library_generation_preserves_newer_synchronous_edits(self):
        from comic_api.state_store import save_library

        db.save(
            "library:book",
            {
                "characters": {
                    "c": {
                        "states": [
                            {
                                "id": "s",
                                "name": "新名称",
                                "description": "新描述",
                                "manually_edited": True,
                                "edited_at": 2,
                                "image": "old.png",
                            }
                        ]
                    }
                }
            },
        )
        stale = {
            "characters": {
                "c": {
                    "states": [
                        {
                            "id": "s",
                            "name": "旧名称",
                            "description": "旧描述",
                            "edited_at": 1,
                            "image": "new.png",
                        }
                    ]
                }
            }
        }
        save_library("library:book", stale)
        row = db.get("library:book")["characters"]["c"]["states"][0]
        self.assertEqual(row["description"], "新描述")
        self.assertEqual(row["image"], "new.png")
        self.assertTrue(row["needs_regeneration"])

    def test_export_soft_delete_hides_record_without_removing_file(self):
        from comic_api import export_store

        root = self.root / "exports"
        pdf = root / "batch" / "reader.pdf"
        pdf.parent.mkdir(parents=True)
        pdf.write_bytes(b"test")
        from comic_pipeline.export_results import scan

        rows = scan(root)
        deleted = export_store.delete(root, str(pdf))
        self.assertTrue(deleted["deleted_at"])
        self.assertTrue(pdf.is_file())
        self.assertEqual(export_store.visible(rows), [])
        with self.assertRaises(ValueError):
            export_store.delete(root, str(self.root / "outside.pdf"))

    def test_caption_is_below_original_image(self):
        from PIL import Image

        from comic_pipeline.captions import below_image

        source = Image.new("RGB", (320, 200), "red")
        result = below_image(source, "An hour later.")
        self.assertGreater(result.height, source.height)
        self.assertEqual(result.crop((0, 0, 320, 200)).tobytes(), source.tobytes())

    def test_scene_outfit_replaces_default_card_in_final_prompt(self):
        from comic_pipeline.models import Shot
        from comic_pipeline.prompts import shot_image_prompt

        person = Character(
            name="陈明",
            age="28岁",
            gender="男",
            hard_features={"hair": "黑色短发", "outfit": "黑色西服"},
        )
        project = Project(characters=[person])
        shot = Shot(
            characters=[person.name],
            description="在泳池浅水区向前游动",
            action="双臂划水",
            scene="泳池",
            character_outfits={person.name: "蓝色泳裤，上身未着衣，赤足"},
        )
        prompt = shot_image_prompt(project, shot, cast=[{"name": person.name, "card": "黑色西服"}])
        self.assertIn("蓝色泳裤", prompt)
        self.assertNotIn("黑色西服", prompt)

    def test_state_summary_cannot_drop_explicit_outfit(self):
        from comic_pipeline.state_assets import state_prompt

        person = Character(name="林青")
        asset = {
            "description": "旧描述",
            "scene_plan": {
                "render_summary": "坐在地面软垫上",
                "scene_details": {"clothing_details": "蓝色上衣与黑色长裤", "location": "地面软垫"},
            },
        }
        prompt = state_prompt(Project(), person, asset)
        self.assertIn("蓝色上衣与黑色长裤", prompt)
        self.assertNotIn("旧描述", prompt)

    def test_shot_sentence_preview_preserves_cast_and_narration(self):
        from comic_pipeline.models import Shot
        from comic_pipeline.shot_editing import preview

        shot = Shot(characters=["林青", "陈明"], source_quote="两人在图书馆桌边交谈。")
        client = Mock()
        client.chat_json.return_value = {
            "description": "二人隔桌交谈",
            "action": "林青递出书本",
            "character_actions": {"林青": "递书", "陈明": "接书"},
            "char_positions": {"林青": "左侧", "陈明": "右侧"},
            "character_outfits": {"林青": "蓝色上衣", "陈明": "灰色外套"},
            "caption": "午后，两人在图书馆见面。",
            "props": ["书"],
        }
        value = preview(shot, {}, "改为递书的瞬间", client)
        self.assertEqual(value["caption"], "午后，两人在图书馆见面。")
        self.assertEqual(shot.characters, ["林青", "陈明"])
        self.assertIn("蓝色上衣", value["character_outfits"]["林青"])

    def test_chapter_single_image_generates_only_selected_neutral_shot(self):
        from comic_pipeline.models import Shot

        first = Shot(description="图书馆窗边阅读", characters=["林青"])
        second = Shot(description="书桌上的书籍", characters=[])
        child = Project(shots=[first, second])
        root = Project(chapters=[{"id": "chapter", "title": "图书馆"}])
        state = Mock()
        state.get_project.return_value = root
        app = FastAPI()
        book_api.install(app, state, lambda *a: "task", lambda jid, fn: fn(), Mock())

        def finish(project, **kwargs):
            self.assertIs(project, child)
            self.assertEqual(kwargs["shot_ids"], [first.id])
            self.assertFalse(kwargs["skip_done"])
            first.status = "已完成"
            first.image_path = "generated.png"

        with (
            patch.object(chapters, "root_book", return_value=root),
            patch.object(chapters, "child_for", return_value=child),
            patch("comic_pipeline.imggen.ShotBatchGenerator") as batch,
            patch.object(Project, "save"),
        ):
            batch.return_value.run.side_effect = finish
            response = TestClient(app).post(
                "/api/book/chapter/shot/generate",
                json={"chapter_id": "chapter", "shot_id": first.id},
            )
            self.assertEqual(response.status_code, 200)
        self.assertEqual(second.image_path, "")
        state.set_project.assert_not_called()
        self.assertEqual(
            task_queue.resources_for("/api/book/chapter/shot/generate"), ["text", "image"]
        )
