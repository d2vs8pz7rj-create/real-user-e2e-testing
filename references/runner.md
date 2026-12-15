# 执行器与项目适配

## 启动和续测

安装依赖见 [仓库首页](../README.md)。以下地址与路径仅作示例，替换成独立核实过的授权测试站。每轮使用全新的输出目录。只信任经审阅的配置文件，配置里的点击可以改变业务状态。

```sh
python scripts/run.py ../qa-local/suite.json --origin https://qa.example.invalid --out ../qa-local/run-01 --module "00 数据看板" --headed
python scripts/run.py ../qa-local/suite.json --origin https://qa.example.invalid --out ../qa-local/run-01 --resume
```

不传 `--module` 或 `--unit` 时按配置顺序逐单元执行。使用 `--plan-only` 可离线生成计划。详见 [配置业务单元与维度](depth.md)。续测校验配置指纹和已通过用例的证据。运行中段落写入 RUNNING，若程序在提交后崩溃，重新进入会标记 REVIEW。只自动执行 NOT_TESTED，且 requires 指向的用例必须全部通过。已失败、受阻、待复核的用例均不会自动重放。先核对单据，再为复测创建新运行目录。一个结果目录同时只能由一个执行器使用。

同一进程中每个业务单元也会建立新的角色会话，结束后关闭浏览器上下文。V3 只续跑同版结果。跨版本请先核实原单状态并排除已完成的写操作。每次启动建立新会话，每个用例开头先通过 open 定位到已知页面。业务引用用已捕获的单号或本轮标记，不依赖上个用例的当前标签页。run.py 退出码 0 表示所选单元完成计划，或只生成了计划。1 表示有用例未通过或运行出错。2 表示所选用例均通过但仍有覆盖缺口，命令行参数错误也会退出 2，请结合报告判断。未选择的单元保留原状态。示例程序仅核对预设的演示行为。

## 配置

完整可运行结构见 [demo.json](../examples/demo.json)。本地示例由 [demo.py](../examples/demo.py) 注入端口和临时凭据，单独运行 demo.json 不会自动启动服务。

- `environment` 取 test、staging 或 demo。`origin` 只写协议、主机和可选端口。不带路径。命令行必须再次指定一致的 origin。它是目标核对手段，不能自动证明站点确实是测试环境。
- `login` 配置站内登录路径与表单定位器。每个角色独立上下文和独立登录账号。`identity` 指向页面持续可见的身份元素，`badge` 填应显示的精确文字。优先使用能区分同角色不同账号的标识。脚本每步前复核，不符停止该角色操作。
- `timeout_ms` 是定位与断言超时。浏览器上下文禁用下载保存、服务工作线程和 WebSocket，并拦截普通跨源网络请求。依赖外部资源、弹出新窗口、跨域认证或实时通道的应用需要专门适配。这些限制不能替代测试网络隔离。
- `modules` 使用有序数组，name 唯一。每个模块包含 cases，各项给出唯一的 id、title、level、steps，可选 requires 数组。依赖只能引用前面的用例。level 可取 smoke、flow、cleanup。建议用短标识和不含个人信息的标题。
- 每步必须有 actor 与 op，可用 label 添加脱敏的人类可读说明。target 支持 CSS 字符串、`{"role":"button","name":"保存"}`、`{"label":"事由"}` 或 `{"text":"我的待办"}`。确保目标单一。禁止通过“取第一个”绕开多条重名记录。
- `{{run}}` 为本轮随机标记；`{{ticket}}` 等引用 capture 提取的本轮标识。不同单据使用不同 key，避免覆盖。当前执行器只处理简短字母数字及下划线、连字符组成的业务编号。

### Excel 账号映射

将 actor 中的 user_env 和 password_env 替换为 xlsx，保留 identity、badge。file_env 是存储工作簿绝对路径的环境变量名。按授权账号表实际布局填写工作表和单元格。示例仅表示配置格式。

```json
{
  "identity": "#signed-in-user",
  "badge": "测试审批人",
  "xlsx": {
    "file_env": "QA_ACCOUNT_BOOK",
    "sheet": "测试账号",
    "status_cell": "B3",
    "enabled": "启用",
    "user_cell": "C3",
    "password_cell": "D3"
  }
}
```

只使用当前测试环境的列，账号和密码均应为文本。工作簿以只读模式打开。未确认、停用或缺失的凭据不用于登录。不得将用户名和密码直接写入普通步骤。

## V3 证据绑定和补查

按 [独立复核说明](v3.md) 配置 types、check、scenario 和可选的 probes。站点、环境、角色和操作摘要用于判断回归可比性，套件可在顶级填写 tenant 和 scope，角色可填写 role。执行器在浏览器启动前检查引用与依赖。复核脚本另行读取独立场景清单。

## 动作和断言

| op | 参数与行为 |
|---|---|
| open | path 为站内绝对路径，如 /requests。只用已获授权的页面 |
| click | target 指定按钮或链接。原生弹窗按下方示例明确决策 |
| fill | target 和 value。仅填业务字段，配合本轮标记 |
| select | target 和 value。对原生下拉框按选项显示文字选择 |
| reload | 在相同身份下刷新，验证状态是否保留 |
| capture | 提取可见单号文本到 key，保存在本轮 refs |
| expect | 目标必须可见且完整文字匹配 value。自动截整页与业务区域，photo 为 true 时另附目标特写 |

每个用例末步必须为 expect。flow 和 cleanup 要有真实点击。脚本只能强制最小证据结构，预期是否真正验证业务由用例设计决定。写操作推荐同时核对业务编号、状态、相关金额和下游待办。结果文字按 Playwright 的文本空白规则匹配。

**原生弹窗示例**

```json
{
  "actor": "employee",
  "op": "click",
  "target": "#withdraw",
  "message": "请填写撤回原因（可选）",
  "dialog": "dismiss",
  "label": "在撤回提示中点取消"
}
```

使用 dismiss 取消或 accept 确认。这里仅适合同步弹窗。应用自己绘制的弹窗用页面按钮操作。弹窗不符或操作超时时先查业务单据，取消也可能被应用错误地当成确认。

## 证据与保密

在 state.json 里记录角色别名、UTC 时间、动作、结果、断言摘要和必要单号。配置指纹、截图哈希用于发现意外变更，不能提供防伪签名。入口检查单列为 smoke。证据文件缺失时，先恢复原始证据或重新实测。运行中生成的 HTML 在用例结束时更新。交付时可按 [报告说明](reports.md) 单独生成模块和复测报告。

## 截图与遮挡

启用整页取证前检查页面范围和敏感字段。在配置根节点增加以下结构。旧配置缺少 evidence 时执行器会在登录前停止，防止把原先只允许截图的单个字段直接扩大到整页。更新配置后使用新目录。

```json
{
  "evidence": {
    "region": "main",
    "mask": [".private-name", "[data-private]", "input[name=phone]"],
    "required_mask": ["header .user-name"]
  }
}
```

- `region` 选唯一的业务容器，保留标题、筛选、表头及数据。弹窗等情况可在 expect 步骤单独指定 region。滚动容器需分段核对，高度截断时不能声称全部覆盖。
- `mask` 必填。把可能出现的敏感字段都列在这里。仅在确认整页无需额外遮挡时填空数组。执行器还会合并所有步骤的 mask；定位器建议使用稳定的 CSS。可选遮挡规则没有匹配元素时不会报错。
- `required_mask` 可省略。适合每张图都存在且必须定位的元素，如右上角真实姓名。缺失时阻止截图。身份不符、离开目标站点、出现可见密码框时也不截图。不要依赖自动规则识别全部隐私数据，报告和图片仅在本地授权范围使用。
- 每次 open、reload、capture 记录操作后的整页。click、fill、select 先保存整页再执行，结束后再截整页。弹窗确认和异步操作后用 expect 确认最终结果。每次 expect 都保存整页和业务区域；`photo: true` 增加目标细节图。错误时在可安全取证的前提下保留异常页面，不能重放动作补图。
- 一张图无法覆盖虚拟表格、分页或可滚动的弹窗时，增加切页或滚动后的独立核对步骤。确认每张图保留所属页面和筛选上下文。输出文件包括实际业务画面和标识，不要上传到技能仓库。

### 站点适配脚本

使用已有的 Sessions 会话、通过身份检查的页面和本轮独立目录。将脚本中的页面操作与事件逐一对应，调用同一套截图函数。下例仅展示取证顺序，实际执行需像 run.py 一样在动作前保存 PENDING 事件、处理异常并持久化检查点。每一步使用独立的 prefix，例如 CASE01-003。

```python
from evidence import capture, missing

# step 与 event 记录同一角色和动作。page 来自 sessions.page(step["actor"])。
capture(sessions, page, step, event, folder, prefix, "before")
button.click()
capture(sessions, page, step, event, folder, prefix, "after")

# 对下一步 expect 完成可见结果断言后，使用新的事件和编号。
capture(sessions, page, check_step, check_event, folder, check_prefix, "page")
capture(sessions, page, check_step, check_event, folder, check_prefix, "region")
if check_step.get("photo"):
    check_event["detail"] = True
    capture(sessions, page, check_step, check_event, folder, check_prefix, "detail")
```

异常时可用 `failure` 保存现场。用例通过前检查 `missing(record)`，有缺口则复核。截图函数写入 event.photos 和图片摘要，报告按事件顺序展示。保留已发生的失败，即使取证也失败。不得因补证重放操作。
