"""Page-specific test plans and preflight checks. No business operations here."""
import re

from discovery import infer

PROFILES = {
    "general": "01 02 03 04 05 06 07 08 09 10 11 12",
    "login": "01 02 04 09 13",
    "dashboard": "01 03 04 09 10 14",
    "form": "01 02 03 04 07 08 09 12",
    "approval": "01 02 03 04 05 06 07 08 09 10 11 12",
    "finance": "01 02 03 04 07 08 09 10 11 12 15",
    "inventory": "01 02 03 04 08 09 10 11 12 16",
    "report": "01 03 04 09 10 14 17",
    "import": "01 02 03 04 08 09 10 11 12 18",
}
SPECIAL = {
    "13": ("身份与会话", "分别核对授权身份及退出后正常入口状态，避免记录凭据。"),
    "14": ("筛选与汇总", "更换时间范围，复算明细合计与空结果，再核对清空筛选。"),
    "15": ("金额与舍入", "比较逐行取整、汇总取整、审批金额及实际占用。"),
    "16": ("库存变化", "记录初始量、目标数量和结果，区分可用量、占用量及批次。"),
    "17": ("导出对照", "在授权范围内对照筛选条件、列、行数和合计。"),
    "18": ("导入预览与落表", "用合成行核对预览、更改、重复项、部分失败与撤销。"),
}


def method_set(spec, dimensions):
    kinds = spec.get("types") or infer(spec["name"])
    if not isinstance(kinds, list) or any(k not in PROFILES for k in kinds):
        raise ValueError("Unknown page type")
    chosen = {d for kind in kinds for d in PROFILES[kind].split()}
    chosen.update(spec.get("extra", []))
    chosen.update(spec.get("na", {}))
    chosen.update(spec.get("gaps", {}))
    if not chosen <= dimensions.keys():
        raise ValueError("Unknown extra method")
    return kinds, sorted(chosen)


def placeholders(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from placeholders(item)
    elif isinstance(value, list):
        for item in value:
            yield from placeholders(item)
    elif isinstance(value, str):
        pattern = r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}"
        rest = re.sub(pattern, "", value)
        if "{{" in rest or "}}" in rest:
            raise ValueError("Malformed reference")
        yield from re.findall(pattern, value)


def preflight(config):
    """Reject references before their producer, including on isolated unit runs."""
    owners, ancestors = {"run": None}, {}
    for module in config["modules"]:
        for case in module["cases"]:
            cid = case["id"]
            parents = set(case.get("requires", []))
            if not parents <= ancestors.keys():
                raise ValueError("Missing or forward prerequisite")
            ancestors[cid] = parents.union(*(ancestors[p] for p in parents))
            proofs = set()
            for i, step in enumerate(case["steps"], 1):
                for key in placeholders(step):
                    if key not in owners or owners[key] not in {None, cid, *ancestors[cid]}:
                        raise ValueError(f"{cid} step {i}: undefined reference or missing prerequisite")
                if step["op"] == "capture":
                    owners[step["key"]] = cid
                if "check" in step:
                    d = step["check"]
                    if (step["op"] != "expect" or d not in case.get("dimensions", [])
                            or d in proofs or not step.get("label", "").strip()):
                        raise ValueError(f"{cid} step {i}: need one distinct labelled assertion per check")
                    proofs.add(d)
                if "scenario" in step and ("check" not in step or not re.fullmatch(
                        r"[A-Za-z0-9_-]{1,70}", step["scenario"])):
                    raise ValueError("Scenario IDs require a checked assertion")
            if proofs and proofs != set(case.get("dimensions", [])):
                raise ValueError(f"{cid}: unbound coverage claim")
            for probe in case.get("probes", []):
                if set(probe) != {"actor", "label", "target", "value", "path"}:
                    raise ValueError("Probes only support explicit page observations")
                if (probe["actor"] not in config["actors"] or not probe["label"].strip()
                        or not probe["target"] or not probe["value"].strip()
                        or not probe["path"].startswith("/") or probe["path"].startswith("//")
                        or "\\" in probe["path"] or list(placeholders(probe["path"]))):
                    raise ValueError("Invalid probe definition")
                for key in placeholders(probe["value"]):
                    if key not in owners or owners[key] not in {None, cid, *ancestors[cid]}:
                        raise ValueError("Unbound probe reference")


def inventory_plan(inventory):
    """Produce non-executable planning prompts without consulting the suite or history."""
    from depth import DIMENSIONS
    results = []
    seen = set()
    for unit in inventory["units"]:
        uid = unit["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", uid) or uid in seen or not unit["name"].strip():
            raise ValueError("Duplicate or invalid inventory unit")
        seen.add(uid)
        kinds, methods = method_set(unit, DIMENSIONS)
        entries = unit.get("scenarios", [])
        ids = set()
        for item in entries:
            if (not re.fullmatch(r"[A-Za-z0-9_-]{1,70}", item["id"]) or item["id"] in ids
                    or item["dimension"] not in DIMENSIONS or not item["title"].strip()):
                raise ValueError("Invalid independent scenario")
            ids.add(item["id"])
            if item["dimension"] not in methods:
                methods.append(item["dimension"])
        results.append(dict(id=uid, name=unit["name"], types=kinds, scenarios=entries,
                            methods={d: DIMENSIONS[d] for d in sorted(methods)}))
    if not results:
        raise ValueError("Empty inventory")
    return results


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    from artifacts import save

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists() or args.out.suffix != ".json":
        parser.error("Choose a new JSON output file")
    data = json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    save(args.out, json.dumps(inventory_plan(data), ensure_ascii=False, indent=2).encode())
    print(args.out)
