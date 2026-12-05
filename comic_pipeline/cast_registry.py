"""Conservative book-wide identity matching; outfits never define identity."""

import copy
import re

GENERIC = {
    "他",
    "她",
    "它",
    "我",
    "你",
    "他们",
    "她们",
    "先生",
    "小姐",
    "姐姐",
    "哥哥",
    "老板",
    "师父",
    "主人",
    "大人",
    "父亲",
    "母亲",
    "丈夫",
    "妻子",
    "女儿",
    "儿子",
    "同事",
    "老师",
    "同学",
}


def normal(value):
    return re.sub(r"\s+", "", str(value or "")).casefold()


def aliases(row):
    return {
        normal(value)
        for value in row.get("aliases", [])
        if normal(value) and str(value) not in GENERIC
    }


def compatible(old, new):
    male = {"男", "男性", "male"}
    female = {"女", "女性", "female"}
    a, b = normal(old.get("gender")), normal(new.get("gender"))
    if (a in male and b in female) or (a in female and b in male):
        return False
    return True


def merge_rows(rows):
    output = []
    conflicts = []
    for incoming in rows:
        if not isinstance(incoming, dict) or not str(incoming.get("name", "")).strip():
            continue
        row = copy.deepcopy(incoming)
        name = normal(row["name"])
        names = aliases(row)
        candidates = [
            old
            for old in output
            if normal(old["name"]) == name or name in aliases(old) or normal(old["name"]) in names
        ]
        if len(candidates) == 1 and compatible(candidates[0], row):
            old = candidates[0]
            old_name = old["name"]
            if normal(old_name) in names and name not in aliases(old) and normal(old_name) != name:
                old["name"] = row["name"]
            old["aliases"] = list(
                dict.fromkeys(
                    list(old.get("aliases", []))
                    + list(row.get("aliases", []))
                    + ([old_name] if old_name != old["name"] else [])
                )
            )
            for key, value in row.items():
                if value and not old.get(key):
                    old[key] = value
            continue
        if candidates:
            conflicts.append(
                {
                    "name": row["name"],
                    "reason": "同名/别名存在身份冲突，需人工核对",
                    "candidates": [old["name"] for old in candidates],
                }
            )
            if any(not compatible(old, row) for old in candidates):
                qualifier = str(row.get("identity") or row.get("gender") or "身份待确认")[:30]
                row["aliases"] = list(dict.fromkeys(list(row.get("aliases", [])) + [row["name"]]))
                row["name"] = row["name"] + "·" + qualifier
                if any(old["name"] == row["name"] for old in output):
                    continue
            else:
                continue
        output.append(row)
    conflicts = list({(r["name"], r["reason"]): r for r in conflicts}.values())
    return output, conflicts
