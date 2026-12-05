"""Keep ambiguous legacy files, but never use them as canonical identity assets."""

import copy
import time
from collections import defaultdict

from comic_pipeline.models import Project

FIELDS = ("main_visual", "face_ref", "pose_sheet", "top_view", "triple_view")


def quarantine(projects):
    owners = defaultdict(set)
    for p in projects:
        for c in p.characters:
            for path in [
                *(getattr(c, f, "") for f in FIELDS),
                *c.views.values(),
                *c.view_paths.values(),
            ]:
                if path:
                    owners[path].add(p.book_id or p.id)
    changed = []
    for p in projects:
        if p.book_id:
            continue
        count = 0
        for c in p.characters:
            if any(len(owners.get(getattr(c, f, ""), set())) > 1 for f in FIELDS):
                p.settings.setdefault("quarantined_character_assets", {})[c.id] = {
                    "archived_at": time.time(),
                    "reason": "cross_project_shared_path",
                    "assets": {
                        f: copy.deepcopy(getattr(c, f)) for f in (*FIELDS, "views", "view_paths")
                    },
                }
                for f in FIELDS:
                    setattr(c, f, "")
                c.views, c.view_paths = {}, {}
                c.image_status, c.pose_status = "待生成", "待生成"
                c.error = "旧参考图曾被不同作品共用，请重新生成默认预设；上传照片保留"
                count += 1
        if count:
            p.save()
            changed.append((p.id, count))
    return changed


def migrate():
    projects = []
    for path in Project.list_projects():
        try:
            projects.append(Project.load(path))
        except (OSError, ValueError):
            continue
    return quarantine(projects)
