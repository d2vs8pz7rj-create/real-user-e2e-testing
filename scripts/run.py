"""Run an ordered suite. Test definitions and reports stay local to the operator."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright, TimeoutError as BrowserTimeout
from artifacts import checkpoint, report, digest, check_photo
from evidence import ACTIONS, capture, pictures, required, problems
from discovery import clicked, observe
from planner import preflight, placeholders
from regression import signature
from depth import build_units, select_units, exit_code
from browser import Sessions, Blocked, base, target


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(config):
    check(config.get("environment") in ("test", "staging", "demo"), "Test environment required")
    base(config["origin"])
    policy = config.get("evidence", {})
    check(policy.get("region") and isinstance(policy.get("mask"), list),
          "Review full-page privacy first. Configure evidence.region and evidence.mask")
    check(isinstance(policy.get("required_mask", []), list), "Invalid required masks")
    for actor, spec in config["actors"].items():
        check(actor and spec.get("identity") and spec["badge"].strip(), "Missing identity check")
    build_units(config)
    preflight(config)
    seen = set()
    keys = set()
    levels = ("flow", "smoke", "cleanup")
    ops = {"open", "click", "fill", "select", "reload", "expect", "capture"}
    check(config["modules"], "Missing modules")
    modules = set()
    for module in config["modules"]:
        check(module["name"].strip() and module["name"] not in modules
              and (module["cases"] or module.get("units")), "Invalid module")
        modules.add(module["name"])
        for case in module["cases"]:
            cid = case["id"]
            check(re.fullmatch(r"[A-Za-z0-9_-]{1,70}", cid) and cid.casefold() not in {i.casefold() for i in seen}, "Invalid case id")
            check(case["level"] in levels and case["title"], "Specify level and title")
            check(set(case.get("requires", [])) <= seen, "Dependencies must precede the case")
            steps = case["steps"]
            check(steps and steps[-1]["op"] == "expect", "Last step must verify a visible result")
            check(any(s["op"] in ("open", "click", "reload") for s in steps), "No UI action")
            if case["level"] != "smoke":
                check(any(s["op"] == "click" for s in steps), "Flow requires interaction")
            for step in steps:
                op = step["op"]
                check(isinstance(step.get("mask", []), list), "Invalid step mask")
                check(step["actor"] in config["actors"] and op in ops, "Unknown role or action")
                if op not in ("open", "reload"):
                    check(step.get("target"), "Missing target")
                if op == "open":
                    check(step["path"].startswith("/") and not step["path"].startswith("//"), "Invalid path")
                if op in ("fill", "select", "expect"):
                    check(isinstance(step["value"], str), "Use string values")
                if op == "expect":
                    check(step["value"].strip(), "Empty expectation")
                if op == "capture":
                    check(re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", step["key"]) and
                          step["key"] != "run", "Invalid capture key")
                    check(step["key"] not in keys, "Duplicate capture key")
                    keys.add(step["key"])
                if "dialog" in step:
                    check(op == "click" and step["dialog"] in ("accept", "dismiss")
                          and step.get("message"), "Specify exact dialog and decision")
            seen.add(cid)


def plan(config, fingerprint):
    units = build_units(config)
    owners = {cid: uid for uid, spec in units.items() for cid in spec["cases"]}
    cases = {}
    for module in config["modules"]:
        for case in module["cases"]:
            definition = json.dumps([module["name"], case], sort_keys=True, ensure_ascii=False)
            cases[case["id"]] = dict(
                module=module["name"], title=case["title"], level=case["level"],
                unit=owners[case["id"]], dimensions=case.get("dimensions", []),
                definition=digest(definition.encode()), status="NOT_TESTED", events=[],
                sequence=[[s["actor"], s["op"], s.get("check"), s.get("scenario")]
                          for s in case["steps"]], **signature(config, case)
            )
    return dict(version=3, run="QA-" + uuid4().hex[:12], config=fingerprint,
                environment=config["environment"], units=units, cases=cases, refs={})


def substitute(value, state):
    if isinstance(value, list):
        return [substitute(item, state) for item in value]
    if isinstance(value, dict):
        return {k: substitute(v, state) for k, v in value.items()}
    if isinstance(value, str):
        refs = dict(state["refs"], run=state["run"])
        return re.sub(r"\{\{(\w+)\}\}", lambda m: refs[m[1]], value)
    return value


def perform(sessions, page, step, state, event):
    op = step["op"]
    value = step.get("value")
    if op == "open":
        sessions.goto(page, step["path"])
    elif op == "reload":
        page.reload(wait_until="domcontentloaded")
    else:
        loc = target(page, step["target"])
        if op == "click":
            event["control"] = clicked(loc)
            dialogs = []
            def handle(dialog):
                decision = step.get("dialog") if dialog.message == step.get("message") else None
                dialogs.append(decision)
                if decision == "accept":
                    dialog.accept()
                else:
                    dialog.dismiss()
            page.on("dialog", handle)
            try:
                loc.click()
                if "dialog" in step and not dialogs:
                    page.wait_for_timeout(200)
            finally:
                page.remove_listener("dialog", handle)
            if dialogs != ([step["dialog"]] if "dialog" in step else []):
                raise Blocked("弹窗缺失或与配置不符，需复核单据")
            if dialogs:
                event["action"] += " / " + step["dialog"]
        elif op == "fill":
            if loc.get_attribute("type") == "password":
                raise Blocked("登录凭据仅可由登录配置提供")
            loc.fill(value)
        elif op == "select":
            loc.select_option(label=value)
        elif op == "capture":
            expect(loc).to_be_visible(timeout=sessions.timeout)
            ref = loc.inner_text().strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", ref):
                raise Blocked("单号不是预期格式")
            check(step["key"] not in state["refs"], "Capture key already used")
            state["refs"][step["key"]] = ref
            event["reference"] = ref
        elif op == "expect":
            event["assertion"] = digest(value.encode())
            expect(loc).to_be_visible(timeout=sessions.timeout)
            try:
                expect(loc).to_have_text(value, timeout=sessions.timeout)
            except AssertionError:
                event["mismatch"] = True
    sessions.require_origin(page)


def run_case(sessions, case, state, folder):
    rec = state["cases"][case["id"]]
    rec["status"] = "RUNNING"
    rec.pop("note", None)
    for index, raw in enumerate(case["steps"], 1):
        event = dict(time=now(), actor=raw["actor"], action=raw["op"], result="PENDING")
        for key in ("check", "scenario"):
            if key in raw:
                event[key] = raw[key]
        if raw["op"] == "expect":
            event["objects"] = sorted(set(placeholders(raw["value"])))
        if raw.get("label"):
            event["label"] = raw["label"]
        rec["events"].append(event)
        checkpoint(folder, state)
        page = None
        prefix = f'{case["id"]}-{index:03d}'

        def shot(kind):
            capture(sessions, page, step, event, folder, prefix, kind)

        try:
            step = substitute(raw, state)
            page = sessions.page(step["actor"])
            op = step["op"]
            if op in ACTIONS:
                shot("before")
                checkpoint(folder, state)
            perform(sessions, page, step, state, event)
            if event.get("mismatch"):
                raise AssertionError
            shot("after" if op in ACTIONS else "page")
            if op in ("open", "reload", "click", "expect"):
                event["inventory"] = observe(page)
            if op == "expect":
                shot("region")
                if step.get("photo"):
                    event["detail"] = True
                    shot("detail")
        except Exception as error:
            # Do not retry any action. Preserve partial pictures even if a target vanished.
            if isinstance(error, AssertionError):
                status = "FAIL"
                reason = "页面文字与预期不符" if event.get("mismatch") else "可见结果未满足断言"
            elif isinstance(error, BrowserTimeout):
                status, reason = "BLOCKED", "超时，请核对页面和截图是否完整"
            elif isinstance(error, RuntimeError) and str(error).startswith("STOP:"):
                raise
            else:
                status = "BLOCKED"
                reason = str(error) if isinstance(error, Blocked) else type(error).__name__
            event["result"] = rec["status"] = status
            rec["note"] = f"第 {index} 步 · {reason}"
            if page is not None and not isinstance(error, Blocked):
                try:
                    shot("failure")
                    if op == "expect" and not any(p["kind"] == "region" for p in pictures(event)):
                        shot("region")
                    if event.get("mismatch") and step.get("photo"):
                        shot("detail")
                except Exception as photo_error:
                    if str(photo_error).startswith("STOP:"):
                        raise
                    rec["note"] += "，异常现场截图不完整"
            break
        event["result"] = "OK"
        checkpoint(folder, state)
    else:
        rec["status"] = "PASS"
        if problems(rec):
            rec.update(status="REVIEW", note="截图不完整，需复核")
    checkpoint(folder, state)
    report(folder, state)
    print(case["id"], rec["status"], rec.get("note", ""), flush=True)


def restore(folder, fingerprint, config):
    check(not (folder / "frozen.json").exists(), "Frozen run. Use a new directory")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    check(state["config"] == fingerprint, "Configuration changed, use a new output directory")
    definitions = {c["id"]: c for m in config["modules"] for c in m["cases"]}
    check(state["cases"].keys() == definitions.keys(), "Incomplete case list")
    expected_plan = plan(config, fingerprint)
    check(state.get("version") == 3, "Older runs are read-only. Review existing actions before a new run")
    check(state["environment"] == config["environment"], "Environment changed")
    check(state["units"] == expected_plan["units"], "Unit inventory changed")
    for cid, rec in state["cases"].items():
        planned = expected_plan["cases"][cid]
        check(all(rec.get(k) == v for k, v in planned.items() if k not in ("status", "events")),
              "Case definition changed")
        check(rec["status"] in {"PASS", "FAIL", "BLOCKED", "NOT_TESTED", "RUNNING", "REVIEW"},
              "Unknown checkpoint status")
        check(rec["status"] != "NOT_TESTED" or not rec["events"],
              "Conflicting execution history. Do not replay this run")
        if rec["status"] == "RUNNING":
            rec.update(status="REVIEW", note="中断，先核对原单。未自动重放")
        if rec["status"] == "PASS":
            events = rec["events"]
            check(not problems(rec), "Incomplete evidence")
            steps = definitions[cid]["steps"]
            check(len(events) == len(steps), "Missing steps")
            for e, raw in zip(events, steps):
                if raw["op"] == "capture":
                    check(e.get("reference") and state["refs"].get(raw["key"]) == e["reference"],
                          "Missing or inconsistent captured reference")
                check(e["actor"] == raw["actor"] and e["action"].split(" / ")[0] == raw["op"],
                      "Invalid event sequence")
                if raw["op"] == "expect":
                    expected = substitute(raw["value"], state)
                    check(e.get("assertion") == digest(expected.encode()), "Changed assertion")
                shots = list(pictures(e))
                kinds = {item.get("kind") for item in shots}
                check(required(raw["op"], raw.get("photo")) <= kinds, "Missing screenshot")
                for item in shots:
                    shot = folder / item["photo"]
                    check(shot.resolve().parent == folder.resolve() and shot.is_file(),
                          "Evidence missing")
                    check(check_photo(shot, item), "Evidence changed")
    return state


def probe_failed(browser, config, case, state, folder):
    """Only run configured observation checks, never replay the failed flow."""
    checks = case.get("probes", [])
    parent = state["cases"][case["id"]]
    if not checks or parent["status"] != "FAIL":
        return
    cases = []
    for i, spec in enumerate(checks, 1):
        actor = spec["actor"]
        try:
            value = substitute(spec["value"], state)
        except KeyError:
            parent["note"] += f"。补查 {i} 缺少原单引用，未执行"
            continue
        steps = [dict(actor=actor, op="open", path=spec["path"], label="重新登录后定位原业务页面"),
                 dict(actor=actor, op="expect", target=spec["target"], value=value,
                      label=spec["label"], photo=True)]
        cases.append(dict(id=f"OBS-{i}", title=spec["label"], level="smoke", steps=steps))
    if not cases:
        return
    module = dict(name="原单补查 · " + case["id"], cases=cases)
    scoped = dict(config, modules=[module])
    validate(scoped)
    child = plan(scoped, state["config"])
    child["source_run"] = state["run"]
    out = folder / ("probe-" + case["id"])
    out.mkdir(exist_ok=False)
    initial = list(browser.contexts)
    try:
        # Retain all global and step masks from the original configuration.
        sessions = Sessions(browser, config)
        for check_case in cases:
            run_case(sessions, check_case, child, out)
    finally:
        for context in list(browser.contexts):
            if context not in initial:
                context.close()
    parent["probe"] = {cid: r["status"] for cid, r in child["cases"].items()}
    checkpoint(folder, state)


def execute(config, folder, chosen=None, resume=False, headed=False, unit=None, plan_only=False):
    validate(config)
    data = json.dumps(config, sort_keys=True, ensure_ascii=False).encode()
    fingerprint = digest(data)
    check(not (plan_only and resume), "Planning requires a new directory")
    state = restore(folder, fingerprint, config) if resume else plan(config, fingerprint)
    queue = select_units(state, chosen, unit)
    if not resume:
        folder.mkdir(parents=True, exist_ok=False)
    checkpoint(folder, state)
    report(folder, state)
    if plan_only or not any(u['cases'] for u in queue.values()):
        return state
    records = state["cases"]
    definitions = {c["id"]: c for m in config["modules"] for c in m["cases"]}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        try:
            for uid, spec in queue.items():
                print("UNIT", uid, flush=True)
                # Only durable references and checkpoints cross unit boundaries.
                sessions = Sessions(browser, config)
                try:
                    for cid in spec["cases"]:
                        case = definitions[cid]
                        rec = records[cid]
                        if rec["status"] != "NOT_TESTED":
                            continue
                        if any(records[k]["status"] != "PASS" for k in case.get("requires", [])):
                            rec["note"] = "前置用例尚未通过"
                            continue
                        run_case(sessions, case, state, folder)
                        probe_failed(browser, config, case, state, folder)
                finally:
                    for context in list(browser.contexts):
                        context.close()
                checkpoint(folder, state)
                report(folder, state)
        finally:
            browser.close()
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--origin", required=True, help="Independently verified test origin")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--module")
    parser.add_argument("--unit", help="One business unit ID, without replaying prerequisites")
    parser.add_argument("--plan-only", action="store_true", help="Create coverage inventory without login")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    check(base(args.origin) == base(config["origin"]), "Target mismatch")
    state = execute(config, args.out, args.module, args.resume, args.headed, args.unit, args.plan_only)
    print(args.out / "report.html")
    return 0 if args.plan_only else exit_code(state, args.module, args.unit)


if __name__ == "__main__":
    sys.exit(main())
