"""Downloadable artifacts and explicit partial-export outcomes."""

import json
from pathlib import Path
from urllib.parse import quote


def artifact(path, kind=None):
    path = Path(path)
    if not path.is_file():
        return None
    return {
        "name": path.name,
        "path": str(path),
        "kind": kind or path.suffix.lstrip(".").lower(),
        "size": path.stat().st_size,
        "modified": path.stat().st_mtime,
        "url": "/api/download?path=" + quote(str(path), safe=""),
    }


def summarize(output_dir, files, zip_path, reader=True, zipped=True, warnings=None):
    warnings = list(warnings or [])
    pdfs = [Path(p) for p in files if Path(p).suffix.lower() == ".pdf" and Path(p).is_file()]
    downloads = [artifact(p, "pdf") for p in pdfs]
    archive = artifact(zip_path, "zip") if zip_path else None
    if archive:
        downloads.append(archive)
    if reader and not pdfs:
        warnings.append("未生成 PDF，请查看导出日志；现有图片和文件仍可下载。")
    if zipped and not archive:
        warnings.append("压缩包未生成，请查看打包错误；现有文件仍保留在输出目录。")
    omitted = []
    if not reader:
        omitted.append("本次未选择生成 PDF 阅读文件")
    if not zipped:
        omitted.append("本次未选择打包压缩包")
    return {
        "status": "partial" if warnings else "complete",
        "pdf_path": str(pdfs[0]) if pdfs else "",
        "downloads": downloads,
        "warnings": list(dict.fromkeys(warnings)),
        "omitted": omitted,
        "requested": {"reader": bool(reader), "zip": bool(zipped)},
    }


def scan(root, limit=None, project_ids=None):
    root = Path(root)
    if not root.exists():
        return []
    rows = []
    dirs = sorted(
        (p for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:limit]
    owners = {}
    for folder in dirs:
        owner = ""
        for manifest in folder.glob("*/导出清单.json"):
            try:
                owner = str(json.loads(manifest.read_text(encoding="utf-8")).get("工程id", ""))
            except (OSError, ValueError):
                continue
        owners[folder.name] = owner
        if project_ids is not None and owner not in project_ids:
            continue
        for path in folder.rglob("*.pdf"):
            row = artifact(path, "pdf")
            if row:
                row["group"] = folder.name
                rows.append(row)
    for path in sorted(root.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        if project_ids is not None and owners.get(path.stem) not in project_ids:
            continue
        row = artifact(path, "zip")
        if row:
            row["group"] = path.stem
            rows.append(row)
    return sorted(rows, key=lambda row: row["modified"], reverse=True)
