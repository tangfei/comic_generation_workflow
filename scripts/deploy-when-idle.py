"""Deploy a tested commit/image after work finishes; atomic queue cutover.

The shared task-table lock blocks new submissions only during the short idle
cutover. No accepted model task is cancelled or marked interrupted.
"""

import argparse
import fcntl
import json
import re
import select
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path


class Busy(RuntimeError):
    pass


def run(args, root=None, **kwargs):
    return subprocess.run(args, cwd=root, check=True, **kwargs)


@contextmanager
def idle_queue(database_container):
    process = subprocess.Popen(
        [
            "docker",
            "exec",
            "-i",
            database_container,
            "psql",
            "-U",
            "comic",
            "-d",
            "comic",
            "-At",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    try:
        process.stdin.write(
            "BEGIN;\nSET LOCAL lock_timeout='3s';\nLOCK TABLE tasks IN SHARE ROW EXCLUSIVE MODE;\nSELECT 'QUEUE_COUNT:' || count(*) FROM tasks WHERE state IN ('queued','running','cancelling');\n"
        )
        process.stdin.flush()
        deadline = time.monotonic() + 8
        count = None
        while time.monotonic() < deadline:
            if select.select([process.stdout], [], [], 0.25)[0]:
                line = process.stdout.readline().strip()
                if line.startswith("QUEUE_COUNT:"):
                    count = int(line.split(":", 1)[1])
                    break
            if process.poll() is not None:
                break
        if count is None:
            raise RuntimeError("Could not acquire/check the deployment queue lock")
        if count:
            raise Busy(f"{count} active or queued tasks; keep existing services")
        yield
    finally:
        if process.poll() is None:
            try:
                process.stdin.write("ROLLBACK;\n" + chr(92) + "q\n")
                process.stdin.flush()
                process.communicate(timeout=5)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                process.kill()
                process.communicate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision")
    parser.add_argument("--image")
    parser.add_argument("--root", default="/home/admin/projects/comic_generation_workflow")
    parser.add_argument("--database-container", default="comic-generation-workflow-database-1")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--idle-check", default=str(Path(__file__).with_name("assert-idle.py")))
    args = parser.parse_args()
    if args.check_only:
        try:
            with idle_queue(args.database_container):
                print("PASS idle task-table lock acquired and released")
            return 0
        except Busy as exc:
            print(str(exc), flush=True)
            return 75
    if not args.revision or not re.fullmatch("[0-9a-f]{40}", args.revision) or not args.image:
        parser.error("exact --revision and tested --image are required")
    root = Path(args.root)
    receipt = root.parent / ".comic-deployments" / (args.revision + ".json")
    receipt.parent.mkdir(exist_ok=True)
    previous_message = None
    while True:
        check = subprocess.run(["python3", args.idle_check], capture_output=True, text=True)
        if check.returncode:
            message = check.stderr.strip() or check.stdout.strip()
            if message != previous_message:
                print(message, flush=True)
                previous_message = message
            if args.once:
                return check.returncode
            time.sleep(15)
            continue
        with open("/tmp/comic-generation-workflow-deploy.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(["git", "diff", "--quiet"], root)
            run(["git", "diff", "--cached", "--quiet"], root)
            run(["git", "fetch", "origin", "master"], root)
            run(["git", "merge-base", "--is-ancestor", args.revision, "origin/master"], root)
            run(["git", "checkout", "--detach", args.revision], root)
            run(["docker", "tag", args.image, "comic-generation-workflow:local"], root)
            run(["docker", "compose", "config", "--quiet"], root)
            try:
                with idle_queue(args.database_container):
                    # Stop the old app while new submissions are blocked. Existing work is zero.
                    run(["docker", "compose", "stop", "studio"], root)
            except Busy as exc:
                print(str(exc), flush=True)
                if args.once:
                    return 75
                time.sleep(15)
                continue
            run(["docker", "compose", "up", "-d", "--no-build", "--wait"], root)
            with urllib.request.urlopen("http://127.0.0.1:7870/api/health", timeout=10) as response:
                health = json.load(response)
            assert health.get("ok") and health.get("worker_mode") == "in_process_resource_lanes", (
                health
            )
            run(["docker", "exec", "comic-generation-workflow", "alembic", "current"], root)
            value = {
                "revision": args.revision,
                "image": args.image,
                "deployed_at": time.time(),
                "health": health,
            }
            receipt.write_text(json.dumps(value, indent=2))
            receipt.chmod(0o600)
            print("DEPLOYED " + json.dumps(value), flush=True)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
