"""Stable, non-plaintext comparison keys and conservative regression decisions."""
from urllib.parse import urlsplit

from artifacts import fingerprint
from evidence import problems


def signature(config, case):
    url = urlsplit(config["origin"])
    port = url.port or (443 if url.scheme == "https" else 80)
    actors = {step["actor"] for step in case["steps"]}
    identities = {}
    for actor in actors:
        spec = config["actors"][actor]
        # Do not read credentials. Include the account mapping and UI identity contract.
        identities[actor] = {key: spec[key] for key in
                             ("badge", "identity", "user_env", "role") if key in spec}
        if "xlsx" in spec:
            identities[actor]["xlsx"] = {k: spec["xlsx"].get(k)
                                         for k in ("file_env", "sheet", "user_cell")}
    context = [config["environment"], url.scheme, url.hostname, port,
               config.get("tenant"), config.get("scope"), identities]
    ops = [{k: v for k, v in step.items()
            if k not in ("label", "mask", "region", "photo", "check", "scenario")}
           for step in case["steps"]]
    return dict(context=fingerprint(context),
                behavior=fingerprint([case["level"], case.get("requires", []), ops]))


def decision(rec, old, invalid=()):
    if rec["status"] not in ("PASS", "FAIL") or problems(rec, invalid):
        return "尚无复测结论"
    if not old:
        return "新增失败记录，缺少基线" if rec["status"] == "FAIL" else "新增用例"
    if not rec.get("context") or rec["context"] != old.get("context"):
        return "站点、环境或角色不同或未记录，需复核"
    if not rec.get("behavior") or rec["behavior"] != old.get("behavior"):
        return "操作或预期有变化，需复核"
    if old["status"] not in ("PASS", "FAIL") or problems(old):
        return "上轮缺少完整结论"
    if old["status"] == "FAIL":
        return "本轮未复现，需核对环境与数据" if rec["status"] == "PASS" else "两轮均失败，核对失败步骤"
    return "新增失败，核对回归条件" if rec["status"] == "FAIL" else "两轮均通过"
