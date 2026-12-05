import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from comic_pipeline.document_text import read_docx


class DocumentTextTests(unittest.TestCase):
    def test_paragraphs_entities_tabs_and_line_breaks(self):
        xml = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>A&amp;B</w:t><w:tab/><w:t>C</w:t><w:br/><w:t>D</w:t></w:r></w:p><w:p><w:r><w:t>E</w:t></w:r></w:p></w:body></w:document>'
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "sample.docx"
            with ZipFile(file, "w") as archive:
                archive.writestr("word/document.xml", xml)
            self.assertEqual(read_docx(file), "A&B\tC\nD\nE")


if __name__ == "__main__":
    unittest.main()
