"""Project style selection, snapshots and preview metadata."""

from pathlib import Path

from comic_pipeline import settings, style_registry


def info(project, catalog=None):
    catalog = catalog or style_registry.read()
    identifier = project.style_id or project.style
    row = next((r for r in catalog["styles"] if r["id"] == identifier), {})
    image = row.get("reference_image", "")
    sample = Path(settings.ASSETS_DIR) / "style-previews" / "game-cg.png"
    if not image and identifier == style_registry.CG and sample.is_file():
        image = str(sample)
    return {
        "style": identifier,
        "style_name": row.get("name") or identifier,
        "style_reference_image": image,
        "style_enabled": bool(row.get("enabled") and not row.get("deleted_at")),
    }


def apply(project, identifier):
    catalog = style_registry.read()
    identifier = identifier or catalog["default"]
    row = next(
        (
            r
            for r in catalog["styles"]
            if r["id"] == identifier and r["enabled"] and not r.get("deleted_at")
        ),
        None,
    )
    if row is None:
        raise ValueError("画风不存在、已删除或已停用，请重新选择")
    style_registry.sync(catalog)
    project.style = row["id"]
    project.style_detail = row["prompt"]
    project.style_id = ""
    project.style_ref_path = ""
    project.style_auto = False
    project.style_trigger = ""
    project.style_trigger_custom = False
    project.style_color_ids = []
    project.style_tone = ""
