import tempfile
import unittest
from pathlib import Path

from comic_pipeline.export_results import scan, summarize


class ExportResultTests(unittest.TestCase):
    def test_pdf_zip_links_and_history_are_discoverable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "漫画"
            folder.mkdir()
            pdf = folder / "漫画阅读.pdf"
            pdf.write_bytes(b"%PDF fixture")
            archive = root / "漫画.zip"
            archive.write_bytes(b"PK fixture")
            result = summarize(folder, [pdf], str(archive))
            self.assertEqual(result["status"], "complete")
            self.assertEqual({f["kind"] for f in result["downloads"]}, {"pdf", "zip"})
            self.assertTrue(
                all(f["url"].startswith("/api/download?path=") for f in result["downloads"])
            )
            self.assertEqual(len(scan(root)), 2)

    def test_missing_requested_pdf_and_archive_are_not_reported_as_complete(self):
        result = summarize("/missing", [], "", warnings=["disk full"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["warnings"]), 3)

    def test_unselected_archive_is_explicit_without_failure(self):
        result = summarize("/missing", [], "", reader=False, zipped=False)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["warnings"], [])
        self.assertEqual(len(result["omitted"]), 2)
