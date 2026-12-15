# 真实用户多角色端到端测试

一个可复用的 Codex Skill 和 Python / Playwright 浏览器执行器。适合需要切换申请人、审批人、经办人来验证同一笔业务的系统。全量请求会拆成有序模块。每条用例保留操作记录，页面打开与业务闭环分别统计。

## V3 按页面类型规划与验收

先按实际业务拆分，再按单元逐个执行。一个菜单可以包含多个单元。支持八类页面及通用后备方案，可从 18 个维度中组合选择，列出未设计的场景、不适用原因、待补分支及失败后可继续验证的条件。独立盲测在读取历史前固定本轮结果。见 [覆盖计划](references/depth.md) 与 [历史对照](references/reports.md)。

先用独立功能清单生成建议，再将实际业务步骤写入套件。详见 [V3 工作方式和迁移说明](references/v3.md)。可先在本地生成空白覆盖表，无需登录。每次选一个新目录。

```sh
python scripts/planner.py examples/inventory.json --out .runs/independent-plan.json
python scripts/run.py examples/demo.json --origin http://127.0.0.1:8765 --out .runs/plan --plan-only
```

示例分为入口、提交和审批回查三个单元。刻意保留未覆盖维度，展示为什么用例通过后仍可能需要继续测试。演示程序使用随机端口和临时凭据，请用下方专用命令另开目录实跑。

## 先试一个本地流程

需要 Python 3.10+。Windows 写出结果时还需要 Git。建议在独立虚拟环境运行下面的命令。

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python examples/demo.py --out .runs/first --headed
```

示例只监听本机随机端口，自动生成临时账号。两个独立上下文经过登录页、申请人提交、审批人通过、申请人刷新核对，最后清理同一笔记录。去掉 `--headed` 可无窗口执行。每次示例应选择新的输出目录。本地演示不连接企业站点。

查看 `.runs/first/report.html`。同目录下的 `state.json` 是续测记录，整页和业务区域等截图保存为 PNG。附件路径为相对路径，移动报告时保留同目录图片。

## 截图验收

报告按角色和步骤展示整页、业务区域和可选的关键细节。点击、填写、选择分别保留操作前后整页。失败时保留可安全截图的异常现场。每组图片可展开，点击可看原图。

V2 历史记录可离线查看，不能直接跨版本续跑。先核对已执行动作，为未完成部分使用新目录。原有 dimensions 标签需逐一绑定 check 断言。已有配置请先按 [截图与遮挡](references/runner.md#截图与遮挡) 增加 `evidence.region` 与 `evidence.mask`，核对隐私范围后使用新运行目录。旧版报告可以离线重排，缺少完整截图的通过项会列为待复核。

## 三种图文报告

多模块计划默认生成带目录的系统报告。单模块计划生成深度报告。专项复测可以对照两轮结果。三种报告均保留优先问题、操作步骤、可展开截图、单据收尾和未覆盖范围。

运行以下本地示例可直接查看三种版式。首次运行故意模拟申请人刷新后仍看到旧状态，预期 REQ-02 失败，清理未执行。第二轮恢复正常，重新通过浏览器走完流程。

```sh
python examples/reports.py --out .runs/reports
python scripts/review.py .runs/reports/after --inventory examples/inventory.json
```

独立复核示例有意保留空标题和旧窗口两个未覆盖场景，review.py 预期返回 2。查看复核报告中的任务，再按实际业务补测。

- 独立复核与补测清单在 `.runs/reports/after/review.html` 和 `.runs/reports/after/follow-up.json`
- 两个角色在新会话重新核对原单的结果在 `.runs/reports/before/probe-REQ-02/report.html`
- 单模块问题与证据在 `.runs/reports/before/module-report.html`
- 全系统分模块结果在 `.runs/reports/after/system-report.html`
- 专项复测对照在 `.runs/reports/after/retest-report.html`

可用 [报告命令和复核说明](references/reports.md) 离线生成报告。原始执行记录保持不变，实际原因、修复建议和单据收尾由复核人根据证据补充。

## 用在自己的系统

1. 将仓库作为名为 `real-user-e2e-testing` 的完整技能目录放在 Codex 的 skills 目录下，保留 [SKILL.md](SKILL.md) 和配套脚本。也可以只用命令行执行器。
2. 根据 [模块验收方法](references/testing.md) 确定本轮范围。先核对环境，再按真实页面适配登录、账号、菜单和业务步骤。
3. 复制 [示例配置](examples/demo.json) 到仓库外的本地目录，按 [执行说明](references/runner.md) 修改。账号和密码从本机环境变量或外部 Excel 单元格读取。配置与真实报告均不要提交。
4. 运行自测可用 `python -m unittest discover -s tests -v`。其中刻意制造的 FAIL 和 BLOCKED 用于检查误报，最终以单元测试的汇总为准。

**调用示例**

> 使用 $real-user-e2e-testing 按我给的菜单编号逐个测试。先测看板，再测审批。每个模块用不同角色实际操作，核对页面和关联数据。记录失败、阻塞与未覆盖分支，不执行真实付款。中断后优先核对原单。

## 适用范围

这是通用方法和执行代码，未附带特定企业的账号表、站点地址、原始业务数据或内部测试报告。通用执行器支持同源、表单登录、稳定页面身份标识的系统。基于浏览器操作和可见文字验证，不能保证穷尽所有业务分支。遇到多因素认证、跨域 SSO、验证码和高影响动作，按目标环境的授权方式单独处理。
