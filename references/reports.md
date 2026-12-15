# 从本轮证据生成 HTML 报告

执行器自动更新 `report.html`。计划只有一个模块时用单模块版，多模块时用系统版，按计划顺序保留未执行项。执行器的 `--module` 只限制操作范围。交付单模块报告时，按下面的命令另行筛选。

## 固定本轮与历史对照

V2 使用独立的结果目录。盲测先检查原始记录、图片和复核意见，再执行下方第一条命令。第二条命令会校验本轮摘要后再读取上轮记录。没有复核文件时，两条命令都省略 `--notes`。冻结作用于整轮，不支持继续执行。只有确定本轮已收尾或已明确保留缺口后再冻结。

```sh
python scripts/artifacts.py .runs/current --freeze --notes .runs/current/notes.json
python scripts/artifacts.py .runs/current --mode retest --previous .runs/prior --notes .runs/current/notes.json
```

`frozen.json` 保存本轮标识、执行记录及复核意见的摘要。冻结不会改变原执行结果。当前截图在离线生成报告时重新校验。摘要用于识别意外改变，无法证明测试过程中从未看过历史。旧版未分单元的记录可直接对照，不据此称为独立盲测。演示命令已固定第二轮。

对照表统计新增失败、两轮均失败、本轮未复现及条件变化，单列本轮遗漏用例。只有复现条件一致、原因明确且已独立复验时，才在交付结论中写“已修复”。每个业务单元展开后可查看 12 个维度、排除理由、关联用例和缺口。未执行的追查建议不计入已验证数。

## 离线重排

使用 Python 标准库即可，不读取站点配置或凭据，也不触发浏览器操作。Windows 下需有 Git。命令中的目录均包含执行器生成的 `state.json` 和原始 PNG。只读取可信的本地记录。旧版记录缺少环境或用例定义时将提示待核对。

```sh
python scripts/artifacts.py .runs/reports/after --mode system --notes .runs/reports/after/notes.json
python scripts/artifacts.py .runs/reports/before --mode module --module "01 申请审批" --notes .runs/reports/before/notes.json
python scripts/artifacts.py .runs/reports/after --mode retest --previous .runs/reports/before --notes .runs/reports/after/notes.json
```

- `system` 生成 `system-report.html`。先看优先事项和模块目录，再逐个看业务步骤和证据。只有成功操作过的角色计入统计。相同角色别名只计一次。
- `module` 生成 `module-report.html`。多模块计划必须传精确的模块名。问题和复核项靠前显示，直接展开对应操作。只列本模块提取的单号。
- `retest` 生成 `retest-report.html`。必须传入另一轮结果目录。按用例编号对照，比较模块名和用例配置的摘要。若要复测单个模块，可再传 `--module`。对照表引用上轮状态，本轮截图会重新校验。确认环境、数据、角色、复现步骤与原问题一致后再判断修复情况。
- 可用 `--output review-02.html` 在同一目录保留其他版本，文件名使用英文字母、数字、下划线和短横线。相同输出名会被替换。不要在执行器运行期间覆盖它的 `report.html`。

## 补充复核意见

`--notes` 可省略。交付时建议根据实际证据在本轮目录另存 `notes.json`。下面的例子只用于本地故障演示。复制时把 run 改为本轮真实标识，cases 使用用例 ID，records 使用 refs 里的键。所有文字均按纯文本展示。

```json
{
  "run": "QA-example",
  "title": "申请审批复核",
  "cases": {
    "REQ-02": {
      "priority": "P1",
      "expected": "同意后双方均看到已通过。",
      "actual": "申请人刷新原单仍看到待审批。",
      "impact": "申请人无法确认处理结果。",
      "cause": "演示服务对申请人视图启用了故障模拟。",
      "suggestion": "恢复正常视图并再次核对双方状态。"
    }
  },
  "records": {"ticket": "审批人已通过，申请人视图待复核。"},
  "cleanup": "临时演示服务已关闭。",
  "scope": "本轮未测驳回及重新提交。",
  "history": "记录上次复现条件和本轮变化。"
}
```

仅 run 必填。优先级从 P0 到 P3 排序。没有依据时省略原因，写清需进一步核对的内容。补充意见不能改变执行状态。没有人工确认的单据保留“待核对”，不能从清理用例通过推断所有记录都已还原。筛选模块时，标题、范围、历史和收尾说明仍取自同一份意见，需保证措辞适合所选范围。

## 交付前检查

1. 展开优先问题，先看操作前后整页图，再看业务区域和关键特写。点击图片放大，确认实际角色、操作步骤、原单标识及截图能相互印证。失败可能来自断言、数据或页面变化，先核实再归类为产品问题。
2. 区分入口、业务和收尾。分母是本轮计划用例，计划外分支和未触达的高影响动作需手工补充。跨角色或跨模块流程还要核实实际交接。
3. 离线重排会校验本轮选定截图。异常图片不会展示，原执行状态保留在 state.json。整页、操作对照或必要业务区域缺失时，执行通过的用例在报告中改列待复核。旧版单图缺少范围标记，仍可查看，但不能作为完整验收依据。哈希不能代替可信来源。
4. 报告可直接在浏览器打开。发送前确认交付范围和脱敏情况，保留所需 PNG 与 HTML 的相对位置。配置、凭据、原始记录、人工说明和业务截图不入库。
