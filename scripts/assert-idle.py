"""Refuse deployment while persistent work is active; never interrupt a model."""

import json
import subprocess
import sys

result = subprocess.run(
    ["docker", "inspect", "-f", "{{.State.Running}}", "comic-generation-workflow"],
    capture_output=True,
    text=True,
)
if result.returncode != 0 or result.stdout.strip() != "true":
    raise SystemExit(0)
code = """
import importlib
import importlib.util
import json

from sqlalchemy import text

package = "comic_api" if importlib.util.find_spec("comic_api") is not None else "app"
db = importlib.import_module(package + ".database")
with db.engine().connect() as connection:
    rows = connection.execute(text(
        "select state,count(*) from tasks where state in ('queued','running','cancelling') group by state"
    )).all()
print(json.dumps(dict(rows)))
"""
result = subprocess.run(
    ["docker", "exec", "comic-generation-workflow", "python", "-c", code],
    capture_output=True,
    text=True,
)
if result.returncode:
    print("Unable to verify task queue; deployment refused", file=sys.stderr)
    raise SystemExit(2)
counts = json.loads(result.stdout)
if sum(counts.values()):
    print("Deployment deferred: active work is preserved: " + json.dumps(counts), file=sys.stderr)
    raise SystemExit(75)
print("No active work; deployment may continue")
