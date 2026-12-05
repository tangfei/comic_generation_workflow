import unittest

from comic_pipeline import chapters, director, logger, prompts
from comic_pipeline.models import Dialogue, Project, Shot
from comic_pipeline.textutil import chapter_markers


class EnglishSourceTests(unittest.TestCase):
    def test_english_headings_and_original_offsets(self):
        source = (
            "Prologue\nEntry.\n\n# Chapter IV: The Bridge\nA train passed.\n"
            "Chapter one begins later in this story.\n\nChapter 5: The River\nFinal text.\n"
            "Epilogue\nThe End."
        )
        names = [title for _, title in chapter_markers(source)]
        self.assertEqual(
            names, ["Prologue", "Chapter IV: The Bridge", "Chapter 5: The River", "Epilogue"]
        )
        spans = chapters.chapter_spans(source)
        self.assertEqual("".join(source[row["start"] : row["end"]] for row in spans), source)

    def test_english_dialogue_wraps_at_words_without_losing_the_tail(self):
        speech = "The train will cross the old bridge only after the signal; please do not leave until we return."
        shot = Shot(dialogues=[Dialogue(text=speech)])
        director._split_long_speech(shot, limit=20)
        self.assertEqual(" ".join(line.text for line in shot.dialogues), speech)
        self.assertLessEqual(len(shot.dialogues), 3)

    def test_model_prompt_preserves_source_language(self):
        messages = prompts.storyboard_merge_prompt([], Project(novel_text="Chapter 1: The Bridge"))
        self.assertIn("台词与旁白保持英文", messages[0]["content"].replace("英文小说的", ""))


class RuntimeLogTests(unittest.TestCase):
    def test_snapshot_records_are_ordered_and_belong_to_same_session(self):
        log = logger.get_logger()
        log.info("runtime log snapshot one")
        first = logger.log_snapshot(1)
        log.info("runtime log snapshot two")
        second = logger.log_snapshot(2)
        self.assertEqual(first["started_at"], second["started_at"])
        self.assertEqual(len(first["records"]), 1)
        self.assertEqual(first["records"][-1], second["records"][0])
        self.assertLess(second["records"][0]["sequence"], second["records"][1]["sequence"])
        self.assertIn("runtime log snapshot two", second["records"][-1]["message"])
