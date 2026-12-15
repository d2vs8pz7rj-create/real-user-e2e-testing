"""Offline Chinese reports. Data comes from the execution log and optional reviewer notes."""
from collections import Counter
from html import escape
import re

from regression import decision
from depth import DIMENSIONS, assess, select_units
from evidence import TITLES as SHOTS, problems, pictures


TITLES = {"system": "全系统分模块测试报告", "module": "单模块深度测试报告",
          "retest": "专项问题复测报告"}
STATUS = {"PASS": "通过", "FAIL": "失败", "REVIEW": "待复核", "BLOCKED": "受阻",
          "NOT_TESTED": "未执行", "RUNNING": "执行中"}
LEVEL = {"smoke": "入口", "flow": "业务", "cleanup": "收尾"}
FIELDS = {"expected": "预期", "actual": "实测", "impact": "影响",
          "cause": "原因与依据", "suggestion": "修改建议"}
STYLE = """
*{box-sizing:border-box}body{background:#f3f6f7;color:#182f40;margin:0;
font:15px/1.76 "Microsoft YaHei",system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1120px;padding:24px 18px 80px;margin:auto}
header,section,article{background:white;padding:22px 28px;border-radius:13px;
margin:0 0 14px;border:1px solid #dde6ea;scroll-margin-top:78px}
header{background:#103349;color:white;border:0;padding:30px}
header div{color:#8de2d8;letter-spacing:1px}header p{color:#deedf1}
h1{font-size:29px;margin:5px 0}h2{font-size:20px;margin:0 0 9px}h3{font-size:17px;margin:0}
p{margin:6px 0}a,summary{color:#00665f;font-weight:600;text-underline-offset:4px}
summary,button{cursor:pointer}details{border-top:1px solid #e4ebee;margin-top:12px;padding-top:9px}
nav{position:sticky;top:0;background:#f3f6f7;padding:9px 0;display:flex;gap:8px;
overflow-x:auto;border-bottom:1px solid #dae3e7;margin-bottom:14px;z-index:1}
nav a,button{background:white;border:1px solid #ccdadf;border-radius:6px;
padding:5px 11px;text-decoration:none;white-space:nowrap;font:inherit;color:#174455}
nav a:hover,button:hover{background:#d7f3eb}small,footer{color:#526675}small{font-size:13px}
.risk{border-left:5px solid #cf5533}.tag{display:inline-block;padding:1px 9px;
border-radius:5px;background:#eff3f6;color:#445e72;font-size:14px;margin-right:6px}
.PASS{background:#e2f5ef;color:#00665f}.FAIL,.alert{background:#fff0e6;color:#973e1f}
.BLOCKED,.REVIEW,.RUNNING{background:#fff2cf;color:#795710}
.unit{scroll-margin-top:78px}.case{padding:15px 0;border-top:1px solid #dfe7eb;scroll-margin-top:74px}
.case:last-child{padding-bottom:0}.grid{display:grid;gap:12px;
grid-template-columns:repeat(auto-fit,minmax(min(100%,370px),1fr))}
.wide{grid-column:1/-1}
figure{margin:12px 0 0;min-width:0;background:#f4f8fa;padding:10px;border-radius:7px}
figure a{text-decoration:none}figure img{margin:auto}.wide img{width:100%}
figcaption b{display:inline-block;margin-right:8px;color:#133f53}
img{display:block;max-width:100%;border:1px solid #deeaee}
figcaption{font-size:13px;margin-top:6px}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;margin:10px 0}
td,th{padding:9px 12px;border-bottom:1px solid #dfe7eb;text-align:left;vertical-align:top}
th{background:#edf4f6}td:first-child{min-width:7em}
ol{padding-left:24px}li{margin:4px 0}footer{text-align:center}
@media(max-width:680px){body{font-size:14px}main{padding:8px}
header,article,section{padding:15px}h1{font-size:22px}h2{font-size:18px}td,th{padding:6px}}
@media print{nav,footer{display:none}body{background:white}figure,tr{break-inside:avoid}}
"""
TOGGLE = """
document.querySelectorAll('a[href^="#unit-"]').forEach(a => {
  a.onclick = () => { document.getElementById(a.hash.slice(1)).open = true; };
});
const btn = document.querySelector('#all');
const galleries = [...document.querySelectorAll('details.photos')];
function sync(){
  const open = galleries.every(g => g.open);
  btn.textContent = open ? '收起全部截图' : '展开全部截图';
  btn.setAttribute('aria-expanded', String(open));
}
if (btn) {
  btn.onclick = () => {
    const show = galleries.some(g => !g.open);
    galleries.forEach(g => g.open = show);
    sync();
  };
  galleries.forEach(g => g.ontoggle = sync);
  sync();
}
"""


def tag(status):
    return f'<span class="tag {status}">{STATUS[status]}</span>'


def link(target, text):
    return f'<a href="#{target}">{escape(text)}</a>'


def table(headers, rows):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows)
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def section(anchor, title, content, risk=False):
    return (f'<section id="{anchor}" class="{"risk" if risk else ""}">'
            f'<h2>{escape(title)}</h2>{content}</section>')


def result_link(cid, rec):
    return link("case-" + cid, cid + "　" + rec["title"])


def coverage_panel(units, cases, invalid):
    rows, breakdown, follow = [], [], []
    complete = 0
    for uid, spec in units.items():
        stats = assess(spec, cases, invalid)
        n, ok = stats["applicable"], stats["verified"]
        complete += int(stats["outcome"] == "完成计划")
        label = f'{uid} · {spec["name"]}'
        target = f"unit-{len(rows)+1}"
        rows.append([escape(spec["module"]), link(target, label), str(n), str(ok),
                     str(n-ok), stats["outcome"]])
        lines = []
        for d, (result, reason, ids) in stats["rows"].items():
            links = "　".join(link("case-" + cid, cid) + tag(cases[cid]["status"]) for cid in ids)
            lines.append([d + " " + DIMENSIONS[d][0], result, escape(reason), links or "—"])
        extra = "<p>页面类型　" + escape("、".join(spec.get("types", ["旧版"]))) + "</p>"
        if stats["unassigned"]:
            extra += "<p>未指定维度　" + escape("、".join(stats["unassigned"])) + "</p>"
        breakdown.append(f'<details id="{target}" class="unit"><summary>{escape(label)}'
                         f'　已验证 {ok}/{n}　·　{stats["outcome"]}</summary>'
                         + extra + table(["维度", "结论", "原因", "关联用例"], lines) + "</details>")
        for cid in spec["cases"]:
            rec = cases[cid]
            if rec["status"] != "FAIL":
                continue
            hints = [DIMENSIONS[d][1] for d in rec.get("dimensions", [])]
            if not hints:
                hints = ["核对前置数据和预期，换一组对照输入复查失败步骤。"]
            follow.append("<li>" + result_link(cid, rec) + "　" + " ".join(hints) + "</li>")
    intro = (f"<p>{len(units)} 个业务单元中，{complete} 个完成计划。"
             "每个单元按页面类型选择核对项，只有说明原因的不适用项才从分母扣除。"
             "未验证数包含未设计、未执行、受阻、失败和证据不足。</p>")
    body = intro + table(["模块", "业务单元", "适用", "已验证", "未验证", "结论"], rows)
    if follow:
        body += ("<h3>失败后建议追查</h3><p>以下建议尚未执行。先复核原单，再为对照场景单列用例。</p><ol>"
                 + "".join(follow) + "</ol>")
    return section("coverage", "业务单元覆盖情况", body + "".join(breakdown))


def comparison(current, previous, invalid, module=None):
    rows = []
    baseline = previous["cases"]
    counts = Counter()
    for cid, rec in current.items():
        old = baseline.get(cid)
        assessment = decision(rec, old, invalid)
        counts[assessment] += 1
        rows.append([result_link(cid, rec), tag(old["status"]) if old else "—",
                     tag(rec["status"]), assessment])
    omitted = [escape(cid) + " " + tag(r["status"]) for cid, r in baseline.items()
               if cid not in current and (module is None or module == r["module"])]
    return (f'<p>上轮 {escape(previous["run"])}　·　按用例编号对照，'
            '上轮仅引用执行状态，未复查上轮截图。请核对两轮环境、账号和业务数据。'
            '修复结论需人工复核。</p><p>'
            + "　·　".join(f"{k} {v}" for k, v in counts.items()) + "</p>"
            + table(["用例", "上轮", "本轮", "判断"], rows)
            + (f"<p>本轮计划遗漏的历史用例（{len(omitted)}）　" + "、".join(omitted) + "</p>" if omitted else ""))


def detail(cid, rec, notes, invalid, expanded):
    info = notes.get("cases", {}).get(cid, {})
    status = rec["status"]
    start = (f'<div class="case" id="case-{cid}"><small>{cid}　·　{LEVEL[rec["level"]]}</small>'
             f'<h3>{tag(status)}{escape(rec["title"])}</h3>')
    if rec.get("unit"):
        labels = "、".join(DIMENSIONS[d][0] for d in rec.get("dimensions", []))
        start += f'<small>业务单元 {escape(rec["unit"])}　{labels}</small>'
    if rec.get("note"):
        start += f'<p>{escape(rec["note"])}</p>'
    if rec.get("probe"):
        outcomes = "　".join(tag(v) for v in rec["probe"].values())
        start += f'<p><a href="probe-{cid}/report.html">查看独立补查</a>　{outcomes}</p>'
    if info:
        start += "<p><small>人工复核记录</small></p>"
        for key, label in FIELDS.items():
            if info.get(key):
                start += f'<p><b>{label}</b>　{escape(info[key])}</p>'
    overview = []
    photos = []
    for i, ev in enumerate(rec["events"], 1):
        caption = f'{ev["actor"]} · {ev.get("label") or ev["action"]}'
        line = f'{ev["time"]} · {ev["actor"]} · {ev["action"]} · {ev["result"]}'
        for key in ("label", "reference"):
            if ev.get(key):
                line += " · " + ev[key]
        if ev.get("check"):
            line += " · 验证 " + DIMENSIONS[ev["check"]][0]
        if ev.get("scenario"):
            line += " · " + ev["scenario"]
        if ev.get("review_basis"):
            line += " · 独立复核依据 " + ev["review_basis"]
        overview.append("<li>" + escape(line) + "</li>")
        for pic in pictures(ev):
            path = pic["photo"]
            kind = pic.get("kind", "legacy")
            label = escape(f'第 {i} 步　{caption}')
            title = SHOTS.get(kind, "未分类截图")
            layout = "wide" if kind in ("page", "failure", "region") else "pair"
            if path in invalid:
                photos.append(f'<p class="alert">{label}　{title}缺失或校验异常</p>')
            else:
                photos.append(f'<figure class="{layout}"><a href="{path}" target="_blank" rel="noopener">'
                              f'<figcaption><b>{title}</b>{label} ↗</figcaption>'
                              f'<img loading="lazy" src="{path}" alt="{title} · {label}"></a></figure>')
    gaps = problems(rec, invalid)
    if gaps:
        start += f'<details class="alert"><summary>操作证据需复核（{len(gaps)} 步）</summary>'
        start += "<ul>" + "".join(f"<li>{escape(gap)}</li>" for gap in gaps) + "</ul></details>"
    if overview:
        start += (f'<details{" open" if expanded else ""}><summary>查看 {len(overview)} 步操作记录'
                  '</summary><ol>' + "".join(overview) + "</ol></details>")
    if photos:
        start += (f'<details class="photos"><summary>查看截图与证据（{len(photos)}）</summary>'
                  '<div class="grid">' + "".join(photos) + "</div></details>")
    return start + "</div>"


def validate_notes(state, notes):
    if notes.get("run") != state["run"]:
        raise ValueError("Notes must identify this run")
    if set(notes) - {"run", "title", "cases", "records", "scope", "history", "cleanup"}:
        raise ValueError("Unknown notes field")
    for cid, info in notes.get("cases", {}).items():
        if cid not in state["cases"] or set(info) - (FIELDS.keys() | {"priority"}):
            raise ValueError("Unknown case or annotation")
        if info.get("priority") not in (None, "P0", "P1", "P2", "P3"):
            raise ValueError("Use P0 to P3")
    if set(notes.get("records", {})) - state["refs"].keys():
        raise ValueError("Unknown reference key")


def render(state, valid_photo, *, mode="auto", module=None, previous=None, notes=None, inventory=None):
    if notes is not None:
        validate_notes(state, notes)
    notes = notes or {}
    cases = {cid: rec for cid, rec in state["cases"].items()
             if module is None or rec["module"] == module}
    units = select_units(state, module) if "units" in state else {}
    if (not cases and not units) or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,70}", cid) for cid in cases):
        raise ValueError("Invalid case id or empty selection")
    groups = {spec["module"]: {} for spec in units.values()}
    for cid, rec in cases.items():
        groups.setdefault(rec["module"], {})[cid] = rec
    if mode == "auto":
        mode = "module" if len(groups) == 1 else "system"
    if mode == "module" and len(groups) != 1:
        raise ValueError("Select one module with --module")
    if (mode == "retest") != (previous is not None):
        raise ValueError("Only retest mode requires --previous")
    if previous and previous["run"] == state["run"]:
        raise ValueError("Choose a different baseline run")

    events = [ev for rec in cases.values() for ev in rec["events"]]
    actors = {ev["actor"] for ev in events if ev["result"] == "OK"}
    photos = {pic["photo"]: pic for ev in events for pic in pictures(ev)}
    invalid = {path for path, ev in photos.items()
               if not re.fullmatch(r"[A-Za-z0-9_-]+\.png", path) or not valid_photo(path, ev)}
    # Preserve raw outcomes in state.json. A detail alone cannot establish acceptance.
    cases = {cid: (dict(rec, status="REVIEW", note="原执行通过，断言或截图覆盖不足。"
                        + rec.get("note", ""))
                   if rec["status"] == "PASS" and problems(rec, invalid) else rec)
             for cid, rec in cases.items()}
    for group in groups.values():
        for cid in group:
            group[cid] = cases[cid]
    counts = Counter(r["status"] for r in cases.values())
    passed = Counter(r["level"] for r in cases.values() if r["status"] == "PASS")
    totals = Counter(r["level"] for r in cases.values())
    title = notes.get("title") or (next(iter(groups)) + "实测报告" if mode == "module" else TITLES[mode])
    env = {"demo": "本地演示", "test": "测试环境", "staging": "预发布环境"}.get(
        state.get("environment"), "环境未记录")
    nav = [link("top", "结论")]
    if units:
        nav.extend([link("coverage", "覆盖与缺口"), link("review", "补测")])
    if previous:
        nav.append(link("compare", "复测对照"))
    if mode == "system":
        nav.append(link("index", "模块目录"))
    if mode != "system" or len(groups) <= 4:
        nav.extend(link(f"m{i}", name) for i, name in enumerate(groups, 1))
    nav.extend([link("end", "单据与收尾"), link("scope", "范围")])
    toggle = '<button id="all">展开全部截图</button>' if photos else ""
    subtitle = f"{env}　/　{escape(state['run'])}"
    if title != TITLES[mode]:
        subtitle = f"{TITLES[mode]}　/　" + subtitle
    page = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><style>{STYLE}</style></head><body><main id="top">
<header><div>{subtitle}</div>
<h1>{escape(title)}</h1><p>{len(groups)} 个模块　·　{len(actors)} 个有成功步骤的角色
　·　{len(cases)} 条用例　·　{len(photos)-len(invalid)} 张可用截图</p>
<p>{"　".join(f"{STATUS[k]} {counts[k]}" for k in STATUS if counts[k])}</p></header>
<nav>{toggle}{"".join(nav)}</nav>"""]
    findings = [cid for cid, r in cases.items() if r["status"] in ("FAIL", "REVIEW", "BLOCKED")]
    annotations = notes.get("cases", {})

    def priority(cid):
        return annotations.get(cid, {}).get("priority", "")

    findings.sort(key=lambda cid: (priority(cid) or "Z", ["FAIL", "REVIEW", "BLOCKED"].index(
        cases[cid]["status"])))
    summary = []
    if invalid:
        summary.append('<p class="alert">存在缺失或异常截图，证据需复核。原执行记录已保留。</p>')
    if any("photo" in ev for ev in events):
        summary.append('<p class="alert">含旧版截图，无法确认完整页面与操作前后覆盖。原执行结果保留在记录中。</p>')
    for cid in findings:
        rec = cases[cid]
        reason = annotations.get(cid, {}).get("actual") or rec.get("note", "")
        summary.append(f'<p>{priority(cid)} {tag(rec["status"])}{result_link(cid, rec)}'
                       f'　{escape(reason)}</p>')
    if not findings:
        summary.append("<p>当前记录没有失败、受阻或待复核项。请结合未执行范围判断。</p>")
    summary.append("<p>" + "　·　".join(
        f"{label}通过 {passed[k]}/{totals[k]}" for k, label in LEVEL.items() if totals[k]) + "</p>")
    page.append(section("focus", "优先处理与待核对事项", "".join(summary), bool(findings or invalid)))
    if units:
        page.append(coverage_panel(units, cases, invalid))
        from review import audit
        items = audit(units, cases, invalid, inventory)
        caption = "独立清单与本轮证据对照" if inventory else "执行记录自查，尚未对照独立清单"
        if items:
            rows = [[escape(item[k]) for k in ("unit", "category", "task", "source")] for item in items]
            page.append(section("review", "独立查漏与补测清单",
                                f"<p>{caption}。以下项目尚未验证。先确认操作范围，避免重复写入。</p>"
                                + table(["单元", "类别", "待核对", "来源"], rows)))
        else:
            page.append(section("review", "独立查漏与补测清单", "<p>当前记录没有待补项，仍需对照独立的业务清单。</p>"))
    else:
        page.append(section("coverage", "范围提示", "<p>本轮缺少业务单元清单，无法判断业务维度的覆盖情况。</p>"))
    if previous:
        page.append(section("compare", "两轮结果对照", comparison(cases, previous, invalid, module)))
    if mode == "system":
        rows = []
        for i, (name, group) in enumerate(groups.items(), 1):
            roles = sorted({e["actor"] for r in group.values() for e in r["events"]
                            if e["result"] == "OK"})
            stats = Counter(r["status"] for r in group.values())
            rows.append([link(f"m{i}", name), escape("、".join(roles)) or "—",
                         "　".join(f"{STATUS[k]} {n}" for k, n in stats.items())])
        page.append(section("index", "按模块查看", table(["模块", "有成功步骤的角色", "用例结果"], rows)))
    for i, (name, group) in enumerate(groups.items(), 1):
        items = list(group)
        if mode != "system":
            items = [cid for cid in findings if cid in group] + [c for c in items if c not in findings]
        content = "".join(detail(cid, group[cid], notes, invalid,
                                 mode == "retest" or (mode == "module" and cid in findings))
                          for cid in items)
        page.append(section(f"m{i}", name, content or "<p>尚未设计用例。</p>"))

    refs = []
    for key, value in state["refs"].items():
        sources = [link("case-" + cid, cid) for cid, rec in state["cases"].items()
                   if cid in cases and any(e.get("reference") == value for e in rec["events"])]
        if module is not None and not sources:
            continue
        final = notes.get("records", {}).get(key, "")
        refs.append([escape(value), "、".join(sources) or "—",
                     "人工核对　" + escape(final) if final else "待核对"])
    end = table(["单号", "提取用例", "最终状态"], refs) if refs else "<p>所选范围无已提取单号。</p>"
    for cid, rec in cases.items():
        if rec["level"] == "cleanup":
            end += f'<p>{tag(rec["status"])}{result_link(cid, rec)}</p>'
    if notes.get("cleanup"):
        end += "<p>人工收尾记录　" + escape(notes["cleanup"]) + "</p>"
    page.append(section("end", "单据状态与收尾", end))
    scope = "<p>入口通过仅说明对应页面检查成功。业务通过仅覆盖已配置的断言。</p>"
    if module is not None:
        scope += f"<p>仅展示所选模块，其他模块共 {len(state['cases'])-len(cases)} 条用例未列入。</p>"
    for cid, rec in cases.items():
        if rec["status"] not in ("PASS", "FAIL"):
            scope += f'<p>{tag(rec["status"])}{result_link(cid, rec)}　{escape(rec.get("note", ""))}</p>'
    scope += "<p>未覆盖分支　" + escape(notes.get("scope") or "未补充计划外范围") + "</p>"
    if notes.get("history"):
        scope += "<p>历史记录　" + escape(notes["history"]) + "</p>"
    page.append(section("scope", "范围与历史记录", scope))
    page.append(f'<footer>{link("top","返回顶部")}　·　操作时间采用 UTC</footer>'
                f'</main><script>{TOGGLE}</script></body></html>')
    return "\n".join(page)
