"""Plan and assess business units without logging in or reading previous runs."""
from collections import defaultdict
import re

from evidence import missing


DIMENSIONS = {
    "01": ("正常业务流程", "改变一项前置条件，核对同一业务对象的终态。"),
    "02": ("必填与异常输入", "对照空值、非法值和更正后重试。"),
    "03": ("数量、金额与时间边界", "换单行和多行、阈值两侧、跨期组合，独立复算并核对舍入顺序。"),
    "04": ("多角色权限差异", "用两个授权角色从正常菜单核对同一对象的可见内容和操作。"),
    "05": ("本人申请与角色重叠", "对照普通申请、本人申请和兼岗路线，核对实际接收人。"),
    "06": ("驳回、退回与重提", "改变退回节点，修改一项内容，核对历史记录与新一轮进度。"),
    "07": ("撤回、取消与作废", "分别核对取消弹窗、确认撤回、作废后原单和新单的可用操作。"),
    "08": ("重复操作与多窗口", "用第二个窗口复核旧页面，核对是否出现重复结果。"),
    "09": ("刷新与状态保留", "先切换菜单再刷新，核对待办、详情与筛选条件。"),
    "10": ("跨页面一致性", "对照预览、详情、列表、统计及操作记录。"),
    "11": ("上下游联动", "跟踪占用、释放、拆分和关闭，核对上游状态与下游余额。"),
    "12": ("清理与最终状态", "复核本轮单据、残留通知、余额和允许清理的范围。"),
}


def build_units(config):
    """The declared inventory survives even when there are no cases for a unit."""
    units = {}
    for index, module in enumerate(config["modules"], 1):
        fallback = dict(id=f"M{index}", name=module["name"])
        specs = module.get("units", [fallback])
        if not specs:
            raise ValueError("Empty unit inventory")
        ids = []
        for spec in specs:
            uid = spec["id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", uid) or uid in units or not spec["name"].strip():
                raise ValueError("Use unique unit IDs and nonempty names")
            na, gaps = spec.get("na", {}), spec.get("gaps", {})
            for mapping in (na, gaps):
                if not isinstance(mapping, dict) or not all(
                        key in DIMENSIONS and isinstance(reason, str) and reason.strip()
                        for key, reason in mapping.items()):
                    raise ValueError("Every exclusion or gap requires a dimension and reason")
            if na.keys() & gaps.keys() or len(na) == len(DIMENSIONS):
                raise ValueError("Conflicting or fully excluded unit")
            units[uid] = dict(module=module["name"], name=spec["name"], na=na, gaps=gaps, cases=[])
            ids.append(uid)
        position = 0
        for case in module["cases"]:
            uid = case.get("unit", ids[0] if len(ids) == 1 else None)
            if uid not in ids or ids.index(uid) < position:
                raise ValueError("Group cases by their declared unit order")
            position = ids.index(uid)
            dims = case.get("dimensions", [])
            if (not isinstance(dims, list) or not all(d in DIMENSIONS for d in dims)
                    or len(set(dims)) != len(dims) or set(dims) & units[uid]["na"].keys()):
                raise ValueError("Invalid, duplicate or excluded dimension")
            if case["level"] == "smoke" and dims:
                raise ValueError("Entry checks cannot establish business coverage")
            if case["level"] == "cleanup" and set(dims) - {"12"}:
                raise ValueError("Cleanup checks may only cover dimension 12")
            units[uid]["cases"].append(case["id"])
    return units


def assess(unit, cases, invalid=()):
    """Measure against the inventory, never the number of cases or screenshots."""
    selected = {cid: cases[cid] for cid in unit["cases"]}
    mapping = defaultdict(list)
    for cid, rec in selected.items():
        for d in rec.get("dimensions", []):
            mapping[d].append(cid)
    rows = {}
    for d in DIMENSIONS:
        ids = mapping[d]
        records = [selected[cid] for cid in ids]
        if d in unit["na"]:
            result, reason = "不适用", unit["na"][d]
        elif d in unit["gaps"]:
            result, reason = "有缺口", unit["gaps"][d]
        elif not ids:
            result, reason = "未设计", "缺少适用用例"
        elif any(r["status"] != "PASS" for r in records):
            result, reason = "未通过", "检查失败、阻塞或尚未执行的用例"
        elif any(missing(r, invalid) or not r["events"][-1].get("assertion")
                 or any(e["result"] != "OK" for e in r["events"]) for r in records):
            result, reason = "待复核", "操作或截图证据不完整"
        elif d == "04" and len({e["actor"] for r in records for e in r["events"]
                                 if e["action"] == "expect"}) < 2:
            result, reason = "待复核", "缺少第二个角色的结果断言"
        elif d == "09" and not any(e["action"] == "reload" for r in records for e in r["events"]):
            result, reason = "待复核", "缺少刷新操作"
        else:
            result, reason = "已验证", ""
        rows[d] = (result, reason, ids)
    applicable = len(DIMENSIONS) - len(unit["na"])
    verified = sum(result == "已验证" for result, _, _ in rows.values())
    unassigned = [cid for cid, rec in selected.items()
                  if rec["level"] != "smoke" and not rec.get("dimensions")]
    statuses = {rec["status"] for rec in selected.values()}
    if "FAIL" in statuses:
        outcome = "存在失败"
    elif "BLOCKED" in statuses:
        outcome = "存在阻塞"
    elif "REVIEW" in statuses:
        outcome = "待复核"
    elif verified != applicable or unassigned or statuses != {"PASS"}:
        outcome = "继续测试"
    else:
        outcome = "完成计划"
    return dict(rows=rows, applicable=applicable, verified=verified, outcome=outcome,
                unassigned=unassigned)


def select_units(state, module=None, unit=None):
    selected = {uid: spec for uid, spec in state["units"].items()
                if (module is None or spec["module"] == module) and (unit is None or uid == unit)}
    if not selected:
        raise ValueError("Unknown module or unit selection")
    return selected


def exit_code(state, module=None, unit=None):
    chosen = select_units(state, module, unit)
    cases = state["cases"]
    if any(cases[cid]["status"] != "PASS" for spec in chosen.values() for cid in spec["cases"]):
        return 1
    return 2 if any(assess(spec, cases)["outcome"] != "完成计划" for spec in chosen.values()) else 0
