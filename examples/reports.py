"""Generate three sample reports from two real runs of the local demo."""
import argparse
import json
from pathlib import Path

from demo import demo, execute
from artifacts import report, save, freeze


def annotate(folder, state, **fields):
    notes = {"run": state["run"], **fields}
    save(folder / "notes.json", json.dumps(notes, ensure_ascii=False, indent=2).encode())
    return notes


def generate(root):
    root.mkdir(parents=True, exist_ok=False)
    before, after = root / "before", root / "after"
    with demo() as (config, app):
        port = app.server_port
        app.stale_employee_view = True
        baseline = execute(config, before)
        if ([r["status"] for r in baseline["cases"].values()] !=
                ["PASS", "PASS", "FAIL", "NOT_TESTED"] or
                not app.ticket or app.ticket["state"] != "已通过" or
                not baseline["cases"]["REQ-02"]["events"][-1].get("mismatch")):
            raise RuntimeError("Unexpected demo baseline. Inspect the original run.")
    scope = "仅验证本地示例的提交及同意路径。未测退回、撤回或外部通知。"
    first = annotate(before, baseline, title="申请审批 · 申请人刷新后仍显示待审批",
                     cases={"REQ-02": {
                         "priority": "P1", "expected": "审批人同意后，申请人刷新原单显示已通过。",
                         "actual": "审批人看到已通过，申请人刷新同一单号仍显示待审批。",
                         "impact": "申请人无法从列表确认处理结果。",
                         "cause": "演示服务刻意将申请人视图的已通过替换为待审批。",
                         "suggestion": "移除演示中的状态替换，再用同一用例核对双方视图。"}},
                     records={"ticket": "演示服务内存中已通过，申请人视图异常。"},
                     cleanup="前置用例失败，未执行页面清理。临时服务已关闭。", scope=scope)
    print(report(before, baseline, notes=first, mode="module", module="01 申请审批",
                 filename="module-report.html", verify_photos=True))
    with demo(port) as (config, app):
        current = execute(config, after)
        if any(r["status"] != "PASS" for r in current["cases"].values()) or app.ticket:
            raise RuntimeError("Unexpected retest. Inspect the original run.")
    second = annotate(after, current, scope=scope,
                      cases={"REQ-02": {"expected": "申请人与审批人均显示已通过。",
                                        "actual": "两个角色核对同一单号，审批结果一致。"}},
                      records={"ticket": "已通过，清理后刷新列表为空。"},
                      cleanup="已核对本轮临时应用没有剩余申请。",
                      history="本轮关闭申请人视图的演示故障，使用新测试单重复相同步骤。")
    print(report(after, current, notes=second, mode="system", filename="system-report.html",
                 verify_photos=True))
    freeze(after, current, second)
    print(report(after, current, notes=second, mode="retest", previous=baseline,
                 filename="retest-report.html", verify_photos=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args().out)
