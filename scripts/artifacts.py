"""Write local evidence outside version control and render a static HTML report."""
import hashlib
import argparse
import re
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path: Path, data: bytes):
    """Replace a complete artifact only after writing and checking its contents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex + path.suffix)
    if os.name == "nt":
        # Keep the redirect owned by cmd.exe on TipRay-managed Windows hosts.
        if any(c in sys.executable for c in '%!"\r\n'):
            raise ValueError("Unsupported interpreter path")
        cmd = ('cmd.exe /d /v:off /s /c ""' + sys.executable +
               '" -I -S -B -c "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"'
               ' > "' + tmp.name + '""')
        subprocess.run(cmd, cwd=path.parent, input=data, check=True)
        verify(tmp, data)
    else:
        with tmp.open("xb") as f:
            os.chmod(tmp, 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, path)
    if os.name == "nt":
        verify(path, data)


def blob(path):
    actual = subprocess.check_output(
        ["git", "hash-object", "--no-filters", str(path)]
    ).decode().strip()
    return actual


def git_id(data, length=40):
    raw = b"blob " + str(len(data)).encode() + b"\0" + data
    return (hashlib.sha1 if length == 40 else hashlib.sha256)(raw).hexdigest()


def check_photo(path, event):
    if os.name == "nt":
        return blob(path) == event["git_blob"]
    return digest(path.read_bytes()) == event["sha256"]


def verify(path, data):
    actual = blob(path)
    if actual != git_id(data, len(actual)):
        raise RuntimeError("STOP: artifact integrity mismatch")


def checkpoint(folder, state):
    save(folder / "state.json", json.dumps(
        state, ensure_ascii=False, indent=2
    ).encode())


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def freeze(folder, state, notes=None):
    """Fix independent observations before accessing a historical run."""
    from render import validate_notes
    if notes is not None:
        validate_notes(state, notes)
    marker = folder / "frozen.json"
    if marker.exists():
        raise ValueError("This run is already frozen")
    if any(rec["status"] == "RUNNING" for rec in state["cases"].values()):
        raise ValueError("Resolve interrupted cases before freezing")
    if not any(rec["events"] for rec in state["cases"].values()):
        raise ValueError("An empty plan cannot be frozen as a test run")
    saved = json.loads((folder / "state.json").read_text(encoding="utf-8-sig"))
    if saved != state:
        raise ValueError("Current state differs from checkpoint")
    record = dict(run=state["run"], state=fingerprint(state), notes=fingerprint(notes))
    save(marker, json.dumps(record, indent=2).encode())
    return marker


def check_frozen(folder, state, notes=None):
    marker = folder / "frozen.json"
    if not marker.is_file():
        raise ValueError("Freeze this run before comparing history with --freeze")
    record = json.loads(marker.read_text(encoding="utf-8"))
    if record != dict(run=state["run"], state=fingerprint(state), notes=fingerprint(notes)):
        raise ValueError("State or notes differ from the frozen record")


def report(folder, state, *, filename="report.html", verify_photos=False, **options):
    from render import render

    if options.get("previous") is not None and "units" in state:
        check_frozen(folder, state, options.get("notes"))

    if not re.fullmatch(r"[A-Za-z0-9_-]+\.html", filename):
        raise ValueError("Use a simple HTML filename in the run directory")

    def valid_photo(name, event):
        shot = folder / name
        if not shot.is_file() or shot.resolve().parent != folder.resolve():
            return False
        if not verify_photos:
            return True  # Runner already checked the new artifact during save.
        if os.name == "nt" and event.get("git_blob"):
            return check_photo(shot, event)
        # Early runs only stored a SHA-256 digest.
        return digest(shot.read_bytes()) == event.get("sha256")

    page = render(state, valid_photo, **options)
    save(folder / filename, page.encode())
    return folder / filename


def main():
    parser = argparse.ArgumentParser(description="从本地执行记录生成报告，不登录或操作测试站点")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--mode", choices=["auto", "system", "module", "retest"], default="auto")
    parser.add_argument("--module", help="仅显示指定模块，使用完整模块名")
    parser.add_argument("--freeze", action="store_true", help="固定本轮结果与复核意见后停止，禁止续跑")
    parser.add_argument("--previous", type=Path, help="专项复测的上轮结果目录")
    parser.add_argument("--notes", type=Path, help="本轮人工补充记录 JSON")
    parser.add_argument("--output", help="本轮目录内的英文 HTML 文件名")
    args = parser.parse_args()

    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    try:
        state = read(args.folder / "state.json")
        notes = read(args.notes) if args.notes else None
        if args.freeze:
            if args.previous or args.module or args.output or args.mode != "auto":
                parser.error("Freeze the whole run separately before selecting history")
            print(freeze(args.folder, state, notes))
            return
        if args.previous:
            if args.mode != "retest":
                parser.error("--previous requires --mode retest")
            if "units" in state or (args.folder / "frozen.json").exists():
                check_frozen(args.folder, state, notes)
        path = report(args.folder, state, mode=args.mode, module=args.module, verify_photos=True,
                      filename=args.output or f"{args.mode}-report.html",
                      previous=read(args.previous / "state.json") if args.previous else None,
                      notes=notes)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(path)


if __name__ == "__main__":
    main()
