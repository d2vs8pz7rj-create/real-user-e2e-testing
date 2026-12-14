"""Write local evidence outside version control and render a static HTML report."""
import hashlib
import html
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


def report(folder, state):
    esc = html.escape
    rows = []
    counts = {}
    for name, rec in state["cases"].items():
        status = rec["status"]
        counts[status] = counts.get(status, 0) + 1
        events = []
        for ev in rec["events"]:
            label = esc(f'{ev["time"]} · {ev["actor"]} · {ev["action"]} · {ev["result"]}')
            if ev.get("label"):
                label += " · " + esc(ev["label"])
            if ev.get("reference"):
                label += " · " + esc(ev["reference"])
            if ev.get("photo"):
                label += f' <a href="{esc(ev["photo"])}">证据</a>'
            events.append("<li>" + label + "</li>")
        rows.append(
            "<tr><td>" + esc(rec["module"]) + "</td><td>" + esc(name) + "<br>" +
            esc(rec["title"]) + "</td><td>" + esc(rec["level"]) +
            '</td><td class="' + esc(status) + '">' + esc(status) +
            "</td><td>" + esc(rec.get("note", "")) +
            f'<details><summary>{len(events)} 步</summary><ol>' +
            "".join(events) + "</ol></details></td></tr>"
        )
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>业务流程实测记录</title><style>
body{max-width:1150px;margin:3% auto;color:#16364c;font:16px/1.7 system-ui;padding:18px}
table{border-collapse:collapse;width:100%}th,td{padding:12px;border-bottom:1px solid #dee7ec;
text-align:left;vertical-align:top}summary,a{cursor:pointer;color:#00735a}
th{background:#eff5f9}.PASS{color:#00735a}.FAIL,.REVIEW,.BLOCKED{color:#ac3524}
li{font-size:14px;overflow-wrap:anywhere}td:first-child{min-width:6em}
</style><h1>业务流程实测记录</h1>"""
    page += "<p>" + esc(state["run"]) + "　" + "　".join(
        f"{esc(k)} {v}" for k, v in counts.items()
    ) + "</p><p>smoke 只验证入口。flow 和 cleanup 要求操作后断言。REVIEW 需人工核对中断点。</p>"
    page += "<table><tr><th>模块</th><th>用例</th><th>层级</th><th>状态</th><th>说明与步骤</th></tr>"
    page += "".join(rows) + "</table></html>"
    save(folder / "report.html", page.encode())
