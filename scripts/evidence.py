"""Screenshot policy shared by the runner, site adapters and offline reports."""
import re

from artifacts import digest, git_id, save

ACTIONS = {"click", "fill", "select"}
TITLES = {
    "before": "操作前 · 完整页面", "after": "操作后 · 完整页面",
    "page": "完整页面", "failure": "异常现场 · 完整页面",
    "region": "业务区域", "detail": "关键细节", "legacy": "旧版截图",
}


def pictures(event):
    """Read older, single-image events without assigning them a coverage level."""
    if event.get("photo"):
        yield event
    yield from event.get("photos", [])


def required(op, detail=False):
    if op in ACTIONS:
        return {"before", "after"}
    if op == "expect":
        return {"page", "region"} | ({"detail"} if detail else set())
    return {"page"}


def missing(rec, invalid=()):
    gaps = []
    for index, event in enumerate(rec["events"], 1):
        kinds = {pic.get("kind") for pic in pictures(event) if pic["photo"] not in invalid}
        op = event["action"].split(" / ")[0]
        if event["result"] == "OK":
            need = required(op, event.get("detail"))
        elif event["result"] in ("FAIL", "BLOCKED"):
            need = {"failure"} | ({"before"} if op in ACTIONS else set())
        else:
            continue
        absent = need - kinds
        if absent:
            gaps.append(f"第 {index} 步缺少" + "、".join(TITLES[t] for t in sorted(absent)))
    if rec["status"] == "PASS" and not any(
            ev["action"] == "expect" and ev["result"] == "OK" for ev in rec["events"]):
        gaps.append("缺少已核对的业务区域")
    return gaps



def problems(rec, invalid=()):
    """Single integrity verdict shared by reports, coverage, resume and comparison."""
    gaps = missing(rec, invalid)
    status = rec["status"]
    events = rec["events"]
    if status == "NOT_TESTED" and events:
        gaps.append("未执行状态已有操作记录，禁止重放")
    if status not in ("PASS", "FAIL"):
        return gaps
    if not events:
        return gaps + ["无操作记录"]
    if status == "PASS" and (events[-1]["action"] != "expect" or
                             any(e["result"] != "OK" or e.get("mismatch") for e in events)):
        gaps.append("末步不是有效断言或存在未成功步骤")
    if status == "FAIL" and events[-1]["result"] != "FAIL":
        gaps.append("缺少失败步骤")
    expected = rec.get("sequence")
    if expected is not None and (len(events) > len(expected) or
                                 status == "PASS" and len(events) != len(expected)):
        gaps.append("步骤数量与计划不符")
    for i, event in enumerate(events):
        op = event["action"].split(" / ")[0]
        if op == "expect" and event["result"] == "OK" and not event.get("assertion"):
            gaps.append(f"第 {i+1} 步缺少断言摘要")
        if expected is not None and i < len(expected):
            pair = [event["actor"], op, event.get("check"), event.get("scenario")]
            if pair != expected[i]:
                gaps.append(f"第 {i+1} 步与计划不符")
    return gaps


def capture(sessions, page, step, event, folder, prefix, kind):
    """Persist an actual browser image with the same masking rules at all scales."""
    from browser import Blocked, target
    from playwright.sync_api import expect

    if not re.fullmatch(r"[A-Za-z0-9_-]+", prefix):
        raise ValueError("Invalid screenshot prefix")
    config = sessions.config
    policy = config["evidence"]
    actor = config["actors"][step["actor"]]
    if page is not sessions.pages.get(step["actor"]):
        raise Blocked("截图页面与角色会话不匹配")
    sessions.require_origin(page)
    if page.locator('input[type="password"]:visible').count():
        raise Blocked("页面含可见密码框，暂停截图")
    try:
        expect(target(page, actor["identity"])).to_have_text(
            actor["badge"], timeout=sessions.timeout)
    except AssertionError:
        raise Blocked("截图前无法核对角色") from None

    masks = [page.locator('input[type="password"],[autocomplete="one-time-code"]')]
    selectors = policy["mask"] + step.get("mask", [])
    for module in config.get("modules", []):
        for case in module["cases"]:
            for item in case["steps"]:
                for rule in item.get("mask", []):
                    if rule not in selectors:
                        selectors.append(rule)
    for selector in selectors:
        masks.append(target(page, selector))
    for selector in policy.get("required_mask", []):
        field = target(page, selector)
        if not field.count():
            raise Blocked("必要的遮挡区域未找到，未截图")
        masks.append(field)
    opts = dict(mask=masks, mask_color="#334155", animations="disabled", timeout=sessions.timeout)
    sessions.require_origin(page)
    if kind == "region":
        locator = target(page, step.get("region", policy["region"]))
        image = locator.screenshot(**opts)
    elif kind == "detail":
        image = target(page, step["target"]).screenshot(**opts)
    elif kind in {"before", "after", "page", "failure"}:
        image = page.screenshot(full_page=True, **opts)
    else:
        raise ValueError("Invalid image kind")
    sessions.require_origin(page)
    name = f"{prefix}-{kind}.png"
    try:
        save(folder / name, image)
    except Exception as error:
        raise RuntimeError("STOP: screenshot write or integrity check failed") from error
    event.setdefault("photos", []).append(dict(
        kind=kind, photo=name, sha256=digest(image), git_blob=git_id(image)))
