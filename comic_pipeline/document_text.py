"""Read Word paragraphs without launching the desktop application."""

from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


def read_docx(path: str | Path) -> str:
    with ZipFile(path) as document:
        root = ElementTree.fromstring(document.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs = []
    for paragraph in root.findall(".//w:p", ns):
        parts = []
        for node in paragraph.iter():
            if node.tag == "{" + ns["w"] + "}t":
                parts.append(node.text or "")
            elif node.tag == "{" + ns["w"] + "}tab":
                parts.append("\t")
            elif node.tag == "{" + ns["w"] + "}br":
                parts.append("\n")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs).strip()
