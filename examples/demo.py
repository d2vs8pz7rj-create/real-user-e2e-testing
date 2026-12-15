"""Loopback-only training app. No external endpoint or business data."""
import argparse
from contextlib import contextmanager
import html
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
from threading import Thread
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run import execute


class Demo(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def show(self, text):
        data = ("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>本地审批示例</title><style>
*{box-sizing:border-box}body{margin:0;background:#f0f5f7;color:#153b4b;
font:17px/1.65 "Microsoft YaHei",system-ui,sans-serif}
header{display:flex;align-items:center;justify-content:space-between;background:#103349;
color:white;padding:17px 6%}header b{letter-spacing:1px}nav,main{width:86%;max-width:960px;
margin:32px auto}nav{color:#486476;font-size:15px}main{background:#fff;border:1px solid #d7e5ea;
border-radius:12px;padding:34px 42px;min-height:300px}h1{font-size:27px;margin:0 0 25px;
padding-bottom:18px;border-bottom:1px solid #dae7e9}#record,#empty{padding:20px;
color:#145550;background:#e4f6f1;border-radius:7px;width:fit-content}button,a{border:0;
background:#006b61;color:white;border-radius:6px;padding:9px 20px;text-decoration:none;
font:inherit;cursor:pointer}input{font:inherit;padding:8px 14px;border:1px solid #abc2cf;
border-radius:6px;margin-right:10px}form{margin:22px 0}small{color:#466375}</style>"""
                + text + "</html>").encode()
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)

    def go(self, path, token=None):
        self.send_response(303)
        if token:
            self.send_header("Set-Cookie", f"session={token}; Path=/; HttpOnly; SameSite=Strict")
        self.send_header("Location", path)
        self.end_headers()

    def actor(self):
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("session")
        return self.server.sessions.get(cookie.value) if cookie else None

    def do_GET(self):
        user = self.actor()
        if not user:
            return self.show('<form method="post" action="/login"><label>账号<input id="user" '
                             'name="user"></label><label>口令<input type="password" id="password" '
                             'name="password"></label><button>登录</button></form>')
        staff = user == "member"
        badge = "测试申请人" if staff else "测试审批人"
        header = (f'<header><b>流程中心 · 本地演示</b><div id="badge">{badge}</div></header>'
                  '<nav>工作台　 /　 申请审批</nav><main>')
        if self.path == "/":
            label = "我的申请" if staff else "我的待办"
            return self.show(header + f'<h1>首页</h1><a href="/requests">{label}</a></main>')
        if self.path != "/requests":
            return self.send_error(404)
        body = header + ("<h1>我的申请</h1>" if staff else "<h1>我的待办</h1>")
        ticket = self.server.ticket
        if not ticket:
            body += '<p id="empty">暂无申请</p>'
            if staff:
                body += ('<form method="post" action="/submit"><label for="subject">申请标记　</label>\n<input id="subject" '
                         'name="subject"><button id="submit">提交</button></form>')
        else:
            name = html.escape(ticket["title"])
            ref = ticket["ref"]
            body += (f'<div id="record"><span id="ref">{ref}</span> '
                     f'<span id="title">{name}</span> {ticket["state"]}</div>')
            action = "clear" if staff else "approve"
            if staff or ticket["state"] == "待审批":
                label = "清理" if staff else "同意"
                body += (f'<form method="post" action="/{action}"><input type="hidden" '
                         f'name="ref" value="{ref}"><button id="{action}">{label}</button></form>')
        if staff and getattr(self.server, "stale_employee_view", False):
            body = body.replace("已通过", "待审批")
        self.show(body + "</main>")

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        get = lambda key: form.get(key, [""])[0]
        app = self.server
        if self.path == "/login" and app.keys.get(get("user")) == get("password"):
            token = secrets.token_urlsafe(24)
            app.sessions[token] = get("user")
            return self.go("/", token)
        actor = self.actor()
        if (actor == "member" and self.path == "/submit" and not app.ticket
                and re.fullmatch("QA-[a-f0-9]{12}", get("subject"))):
            app.ticket = {"ref": "REQ-" + secrets.token_hex(4),
                          "title": get("subject"), "state": "待审批"}
        elif app.ticket and app.ticket["ref"] == get("ref"):
            if actor == "reviewer" and self.path == "/approve":
                app.ticket["state"] = "已通过"
            elif actor == "member" and self.path == "/clear":
                app.ticket = None
            else:
                return self.send_error(403)
        else:
            return self.send_error(400)
        app.actions.append((actor, self.path))
        self.go("/requests")


@contextmanager
def demo(port=0):
    cfg = json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))
    with HTTPServer(("127.0.0.1", port), Demo) as server:
        server.actions, server.sessions, server.ticket = [], {}, None
        server.keys = {user: secrets.token_urlsafe(24) for user in ("member", "reviewer")}
        cfg["origin"] = "http://127.0.0.1:" + str(server.server_port)
        env = dict(QA_MEMBER="member", QA_REVIEWER="reviewer",
                   QA_MEMBER_KEY=server.keys["member"], QA_REVIEWER_KEY=server.keys["reviewer"])
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        original = {key: os.environ.get(key) for key in env}
        try:
            os.environ.update(env)
            yield cfg, server
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    opts = parser.parse_args()
    with demo() as (cfg, app):
        result = execute(cfg, opts.out, headed=opts.headed)
        print(opts.out / "report.html")
        sys.exit(int(any(t["status"] != "PASS" for t in result["cases"].values())))
