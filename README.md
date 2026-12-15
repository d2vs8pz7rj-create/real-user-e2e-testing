# 真实用户多角色端到端测试

用不同角色在浏览器里跑完同一笔业务，留下可核对的操作记录、页面截图和未测清单。可作为 **Codex Skill** 使用，也可以单独运行 Python / Playwright 脚本。

[看报告](#报告预览) · [安装](#安装) · [跑本地示例](#跑本地示例) · [复制使用案例](#使用案例) · [接入自己的系统](#接入自己的系统)

例如，审批人点了「同意」，申请人刷新后却仍看到「待审批」。要发现这个问题，测试需要记录单号、切换角色、找到原单，再回到申请人视角核对结果。这里把打开页面、完成业务和清理数据分别记录，便于看出流程停在哪里。

## 报告预览

以下三张图来自仓库自带的本机演示。账号和单号由程序临时生成，故障由示例服务模拟。演示不连接企业系统。

**先看哪一步失败，还有哪些分支没测。** 这轮测试在第 8 步发现两个角色看到的状态不一致。依赖它的清理步骤没有执行，报告也单独列出。

![单模块报告列出审批结果不一致、未执行的收尾和每个业务单元还需验证的项目](docs/module.png)

**再看操作证据。** 下面是审批人点击「我的待办」前后的整页截图，以及核对原单时的页面。本地 HTML 报告可以按步骤展开图片、点击查看原图，还会展示配置的业务区域和可安全截取的异常现场。

![审批人打开待办前后的页面和核对同一张申请时的整页截图](docs/evidence.png)

**最后对照复测。** 第二轮关闭模拟故障，用新单重复相同步骤。`REQ-02` 从失败变成通过。报告保留「本轮未复现」的判断，修复结论还需结合两轮环境与数据复核。

![按用例对照首轮和第二轮，区分本轮未复现与上轮没有执行](docs/retest.png)

## 安装

需要 Git、Python 3.10+ 和可安装 Chromium 的环境。Windows 上生成报告时也需要 Git 校验文件。

**使用 Codex** 可将完整仓库克隆到[用户级 Skills 目录](https://learn.chatgpt.com/docs/build-skills)。在 PowerShell、bash 或 zsh 中运行以下两行。只用命令行时可将两行中的目标路径换成普通工作目录。

```sh
git clone https://github.com/d2vs8pz7rj-create/real-user-e2e-testing.git "$HOME/.agents/skills/real-user-e2e-testing"
cd "$HOME/.agents/skills/real-user-e2e-testing"
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

如果 PowerShell 限制脚本执行，可跳过激活，将后续命令开头的 `python` 换成 `.\.venv\Scripts\python.exe`。只有 `python` 命令时，第一行可用 `python -m venv .venv`。

**macOS / Linux**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
```

以下命令均在仓库根目录运行。使用 Codex 时可在新会话输入 `$real-user-e2e-testing`，并说明使用该目录下的虚拟环境。若找不到技能，检查 [SKILL.md](SKILL.md) 是否直接位于技能目录下。

## 跑本地示例

### 走完一次正常审批

```sh
python examples/demo.py --out .runs/first --headed
```

浏览器会打开本机随机端口上的示例服务。申请人提交，审批人登录独立会话核对单号并同意，申请人刷新查看结果，最后清理演示记录。无图形界面时去掉 `--headed`。每次新测试都换一个输出目录。

打开 **`.runs/first/report.html`**，查看入口、提交、审批回查和清理四条用例。截图通过相对路径引用，移动报告时请保留整个运行目录。目录里的 `state.json` 保存执行记录。

### 重现上面的失败和复测

```sh
python examples/reports.py --out .runs/reports
python scripts/review.py .runs/reports/after --inventory examples/inventory.json
```

第一条命令会跑两轮，首轮预期出现一次失败。第二条命令独立核对覆盖范围，**预期退出码为 2**。即使第二轮四条用例都通过，「空标题」和「旧窗口」仍缺少验证。可用下表定位结果。

| 想核对的内容 | 相对于 `.runs/reports/` 的文件 |
| --- | --- |
| 首轮出现了什么问题 | `before/module-report.html` |
| 两个角色重新登录后各自看到什么 | `before/probe-REQ-02/report.html` |
| 各模块执行结果与截图 | `after/system-report.html` |
| 同一用例两轮的变化 | `after/retest-report.html` |
| 还有哪些场景要补测 | `after/review.html` 和 `after/follow-up.json` |

## 使用案例

以下提示词可按授权范围调整。真实测试前先准备可用的角色账号、测试数据和页面配置。无需在提示词中粘贴密码。

**第一次使用，先在本机试跑**

> 使用 $real-user-e2e-testing 和技能目录中的虚拟环境，只运行自带的本地审批演示。用新的输出目录，给我报告路径，并用一张单号说明两个角色分别核对了什么。

**按模块验收审批流程**

> 使用 $real-user-e2e-testing，在已授权的测试环境先测数据看板，再测申请审批。按提交、退回修改、重新提交、审批回查拆开，每个分支记录原单号和最终状态。用独立会话分别登录申请人和审批人。列出失败、阻塞和未验证项。只操作本轮创建的测试单，禁止外部通知和真实付款。

**独立复核库存报表**

> 使用 $real-user-e2e-testing，只读检查库存报表。先根据当前页面和业务规则列出筛选、空结果、批次明细与汇总核对场景。用两个授权角色分别核对各自可见范围，在相同筛选条件下复算明细合计。先固定本轮结果，再读取历史报告做对照。

## 接入自己的系统

1. **盘点范围。** 按菜单顺序拆分业务单元，每个单元写清角色、起点、预期结果和下游影响。参考 [独立清单](examples/inventory.json) 和 [模块验收方法](references/testing.md)。支持八类页面与通用后备方案，可从 18 个维度选取适用项。
2. **适配页面。** 将 [示例套件](examples/demo.json) 复制到仓库外，按 [执行说明](references/runner.md) 配置登录、身份标识、页面选择器、单号提取和断言。从本机环境变量或外部 Excel 读取授权账号。按 [截图与遮挡](references/runner.md#截图与遮挡) 配置 `evidence.region` 和 `evidence.mask`，先检查遮挡效果。
3. **先离线检查。** 下方两条命令仅用示例文件生成计划，不登录、不点击。规划清单列出应测场景，执行套件还需要逐条绑定可核对的业务断言。
4. **分段执行。** 按 [启动和续测](references/runner.md#启动和续测) 使用 `--module` 或 `--unit` 先跑一个小范围。中断后先检查原单，`--resume` 只续跑满足依赖的未测用例。失败、阻塞或待复核的动作不会自动重放。
5. **查漏与复测。** 对照独立清单核验覆盖，记录未测分支。盲测先固定本轮结果，再读历史。固定后的目录不能续跑。真实配置、执行记录和截图均保留在受控位置，未经检查请勿分享。

```sh
python scripts/planner.py examples/inventory.json --out .runs/independent-plan.json
python scripts/run.py examples/demo.json --origin http://127.0.0.1:8765 --out .runs/plan --plan-only
```

通用执行器适用于同源、表单登录且页面上有稳定身份标识的系统。多因素认证、跨域单点登录、验证码或高影响操作需要单独适配并核实授权。执行器依据浏览器中的可见结果判断，已通过的用例只能证明对应场景。

### 进阶说明

- [覆盖计划与维度](references/depth.md) · [V3 工作方式和迁移说明](references/v3.md) · [报告生成与复核](references/reports.md)
- V2 记录可离线查看。跨版本重跑前先核对原单，逐项绑定 `check` 断言，并使用新目录。旧记录缺少完整截图时，通过项需要复核。
- 开发自测可运行 `python -m unittest discover -s tests -v`。测试会刻意制造失败和阻塞以检查误报，最终以单元测试汇总为准。
