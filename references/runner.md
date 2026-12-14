# 执行器与项目适配

## 启动和续测

安装依赖见 [仓库首页](../README.md)。以下地址与路径仅作示例，替换成独立核实过的授权测试站。每轮使用全新的输出目录。只信任经审阅的配置文件，配置里的点击可以改变业务状态。

```sh
python scripts/run.py ../qa-local/suite.json --origin https://qa.example.invalid --out ../qa-local/run-01 --module "00 数据看板" --headed
python scripts/run.py ../qa-local/suite.json --origin https://qa.example.invalid --out ../qa-local/run-01 --resume
```

不传 `--module` 时按配置顺序逐模块执行。续测校验配置指纹和已通过用例的证据。运行中段落写入 RUNNING，若程序在提交后崩溃，重新进入会标记 REVIEW。只自动执行 NOT_TESTED，且 requires 指向的用例必须全部通过。已失败、受阻、待复核的用例均不会自动重放。先核对单据，再为复测创建新运行目录。一个结果目录同时只能由一个执行器使用。

执行器每次启动建立新会话，每个用例开头先通过 open 定位到已知页面。业务引用用已捕获的单号或本轮标记，不依赖上个用例的当前标签页。脚本退出码 0 表示本次选择范围全部通过。未选择的模块仍显示 NOT_TESTED。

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

## 动作和断言

| op | 参数与行为 |
|---|---|
| open | path 为站内绝对路径，如 /requests。只用已获授权的页面 |
| click | target 指定按钮或链接。原生弹窗按下方示例明确决策 |
| fill | target 和 value。仅填业务字段，配合本轮标记 |
| select | target 和 value。对原生下拉框按选项显示文字选择 |
| reload | 在相同身份下刷新，验证状态是否保留 |
| capture | 提取可见单号文本到 key，保存在本轮 refs |
| expect | 目标必须可见且完整文字匹配 value。photo 为 true 时截取该组件，mask 为需要遮住的定位器数组 |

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

只对已核实不含秘密的目标开启 photo，优先截取最小结果区。避免给密码框、身份资料、整张工资表截图。实际单号、报告、截图和配置都应放在授权的本地目录中。不要在命令行参数中传密码。
