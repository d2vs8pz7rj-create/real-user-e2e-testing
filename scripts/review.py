"""Compare UI observations and independent scenarios with the execution log offline."""
import argparse
import copy
import json
from pathlib import Path

from artifacts import digest, report, save
from depth import DIMENSIONS, assess, proof_gap
from evidence import pictures, problems
from planner import inventory_plan


def audit(units, cases, invalid=(), inventory=None):
    tasks = []

    def add(uid, category, task, source):
        tasks.append(dict(unit=uid, category=category, task=task, source=source))

    covered = set()
    for uid, spec in units.items():
        observed, clicked = {}, set()
        stats = assess(spec, cases, invalid)
        for d, (status, reason, ids) in stats["rows"].items():
            if status not in ("已验证", "不适用"):
                title, suggestion = DIMENSIONS[d]
                add(uid, status, f"{title} · {reason}。{suggestion}", ", ".join(ids) or d)
        for cid in spec["cases"]:
            rec = cases[cid]
            issues = problems(rec, invalid)
            if issues:
                add(uid, "证据复核", "、".join(issues), cid)
            if rec["status"] == "FAIL":
                add(uid, "失败追查", "先核对原单，再用独立数据只改变一个条件，对照上下游状态。", cid)
            if cid in stats["unassigned"]:
                add(uid, "未绑定", "补充具体断言及其对应的业务维度。", cid)
            for i, ev in enumerate(rec["events"], 1):
                actor = ev["actor"]
                for word in ev.get("inventory", {}).get("actions", []):
                    observed.setdefault((actor, word), f"{cid} · {i}")
                if ev["result"] == "OK" and ev.get("control"):
                    clicked.add((actor, ev["control"]))
                d = ev.get("check")
                if (rec["status"] == "PASS" and not issues and d in rec.get("dimensions", [])
                        and ev.get("scenario") and not proof_gap(d, rec)):
                    covered.add((uid, d, ev["scenario"]))
        for (actor, word), source in observed.items():
            if (actor, word) not in clicked:
                add(uid, "待查入口", f"{actor} 看到了“{word}”，尚无同名成功点击。核对是否适用。", source)
    if inventory is not None:
        for spec in inventory_plan(inventory):
            uid = spec["id"]
            if uid not in units:
                add(uid, "遗漏单元", spec["name"], "独立清单")
            else:
                for d in sorted(set(spec["methods"]) - set(units[uid].get("methods", []))):
                    add(uid, "遗漏维度", DIMENSIONS[d][0], "独立清单")
            for entry in spec["scenarios"]:
                if (uid, entry["dimension"], entry["id"]) not in covered:
                    add(uid, "待补场景", entry["title"], entry["id"])
    return tasks


def reviewed(state, decisions):
    """Keep manual judgements in a separate view, never change captured evidence."""
    view = copy.deepcopy(state)
    if decisions.get("run") != view["run"]:
        raise ValueError("Wrong review run")
    for item in decisions["checks"]:
        rec = view["cases"][item["case"]]
        i = item["step"]
        if not isinstance(i, int) or not 1 <= i <= len(rec["events"]):
            raise ValueError("Invalid review step")
        event = rec["events"][i-1]
        if (rec["status"] != "PASS" or problems(rec) or event["action"] != "expect"
                or not event.get("check") or event["check"] != item["dimension"]
                or not item["basis"].strip() or "review_basis" in event):
            raise ValueError("Review must identify an intact, successful assertion")
        event["review_basis"] = item["basis"]
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--decisions", type=Path)
    args = parser.parse_args()

    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    inventory = read(args.inventory)
    inventory_plan(inventory)
    folder = args.folder
    state = read(folder / "state.json")
    if state.get("version") != 3:
        parser.error("Independent review requires V3 evidence")
    if args.decisions:
        state = reviewed(state, read(args.decisions))
    invalid = set()
    for rec in state["cases"].values():
        for event in rec["events"]:
            for pic in pictures(event):
                path = folder / pic["photo"]
                if (path.resolve().parent != folder.resolve() or not path.is_file()
                        or digest(path.read_bytes()) != pic.get("sha256")):
                    invalid.add(pic["photo"])
    tasks = audit(state["units"], state["cases"], invalid, inventory)
    output = dict(run=state["run"], pending=tasks)
    save(folder / "follow-up.json", json.dumps(output, ensure_ascii=False, indent=2).encode())
    print(report(folder, state, filename="review.html", inventory=inventory, verify_photos=True))
    return 2 if tasks else 0


if __name__ == "__main__":
    raise SystemExit(main())
