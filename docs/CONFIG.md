# LeadChat 配置说明

## 一、对话模型（后台「模型管理」）

对话模型不通过环境变量配置。启动后登录管理后台，在「模型管理」中添加模型并激活：

- 可添加任意多个模型；同一时刻只有一个模型生效，点击「激活」立即切换，无需重启服务；
- 保存时可点击「测试」先验证连通性；
- 模型列表中 API Key 以掩码显示（保留前 4 后 4），编辑时 Key 留空表示不修改；
- 未激活任何模型时，对话接口返回友好提示，对话功能不可用。

### 支持的模型服务

后台按「公有模型 / 私有模型」两组选择：

| 分组 | 服务 | 模型名示例 | 接口端点 |
|------|------|-----------|----------|
| 公有模型 | DeepSeek | `deepseek-chat`、`deepseek-reasoner`、`deepseek-v4-pro`、`deepseek-flash` | 官方默认，无需填写 |
| 公有模型 | OpenAI | `gpt-5.4-mini`、`gpt-5.4-nano`、`gpt-5.4` | 官方默认，无需填写 |
| 公有模型 | 通义千问 | `qwen-plus`、`qwen3.8-max`、`qwen3.8-flash`、`qwen-turbo` | 百炼兼容端点，自动填充 |
| 公有模型 | 智谱 GLM | `glm-4.7-flash`（免费）、`glm-5.3`、`glm-5.3-flash` | 智谱兼容端点，自动填充 |
| 私有模型 | Ollama | `qwen3.5`、`gpt-oss:20b`、`gemma4`、`llama3.1` | 默认 `http://localhost:11434`（容器内填 `http://host.docker.internal:11434`） |
| 私有模型 | OpenAI 兼容服务 | 模型名按服务实际填写 | 必填，如 vLLM / 内网网关的 `http://host:port/v1` |

> 推荐清单更新于 2026 年 10 月；下拉框支持搜索，也可以直接手填该服务上的任意其他模型名。

> 公有模型只需填写 API Key 并选择模型；私有模型只需填写接口端点（OpenAI 兼容服务端点开启鉴权时可另填 API Key）。显示名称自动生成，无需手工填写。

## 二、环境变量（.env，全部可选）

> 不提供 `.env` 也能直接启动：SQLite、内置本地 Embedding、默认后台密码均已就绪。

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ADMIN_PASSWORD` | `admin123` | 管理后台密码，正式部署建议覆盖 |
| `DATABASE_URL` | SQLite | 数据库连接串；PostgreSQL 示例 `postgresql+asyncpg://user:pass@host:5432/leadchat` |
| `CORS_ORIGINS` | `*` | 允许跨域来源，逗号分隔 |
| `BRANDING_FOOTER_ENABLED` | `true` | 页面底部品牌页脚开关，设为 `false` 关闭 |
| `CONVERSATION_TIMEOUT_MINUTES` | `30` | 对话闲置自动结束阈值（分钟），`0` 关闭 |
| `CHUNK_SIZE` | `500` | 文档切片最大字符数 |
| `CHUNK_OVERLAP` | `50` | 相邻切片重叠字符数 |
| `RAG_TOP_K` | `3` | 每次检索返回的相关片段数 |
| `HISTORY_ROUNDS` | `10` | 携带的历史对话轮数 |
| `RERANK_API_URL` | 空 | 可选 HTTP Rerank 接口完整地址；留空时保持 RRF 排序 |
| `RERANK_API_KEY` | 空 | Rerank 接口 Bearer Token；无鉴权的内网服务可留空 |
| `RERANK_MODEL` | 空 | 重排模型名，如 `BAAI/bge-reranker-v2-m3` |
| `RERANK_TIMEOUT` | `10` | 单次重排请求超时（秒），失败自动回退 RRF |
| `SMTP_HOST` | 空 | 邮件通知 SMTP 服务器；留空时邮件渠道自动跳过 |
| `SMTP_PORT` | `587` | SMTP 端口；465 隐式 SSL 需同时设置 `SMTP_SSL=true` |
| `SMTP_USER` | 空 | SMTP 登录账号（无认证的内网中继可留空） |
| `SMTP_PASSWORD` | 空 | SMTP 登录密码 / 授权码 |
| `SMTP_FROM` | 空 | 发件人地址，留空时使用 `SMTP_USER` |
| `SMTP_TLS` | `true` | 非 SSL 端口是否启用 STARTTLS（587 通常开启） |
| `SMTP_SSL` | `false` | 是否使用隐式 SSL（465 端口设为 `true`，此时忽略 `SMTP_TLS`） |

> ℹ️ Embedding 使用内置本地模型（all-MiniLM-L6-v2，随镜像分发，离线可用、数据不出服务器），不提供也不需要环境变量配置。该模型以英文语料为主，中文知识库也可检索，但语义效果可能弱于专用中文向量模型。

## 三、挂件参数（script 标签 data-* 属性）

```html
<script src="https://chat.example.com/widget/leadchat.min.js"
        data-api="https://chat.example.com"
        data-theme="#4F46E5"
        data-position="right"
        data-welcome="您好！有什么可以帮您？"
        data-title="XX科技"></script>
```

| 属性 | 必填 | 说明 |
|------|------|------|
| `data-api` | 否 | 后端地址，结尾不带 `/`；同源部署（含 `/leadchat/` 等反代子路径）可省略，挂件自动从脚本 URL 推导 |
| `data-assistant` | 否 | 助手 ID（v0.4），缺省使用默认助手 |
| `data-theme` | 否 | 主题色，覆盖后台配置 |
| `data-position` | 否 | `right` / `left`，覆盖后台配置 |
| `data-icon` | 否 | 按钮图标：`chat` / `message` / `headset` / `spark` / `smile` |
| `data-welcome` | 否 | 欢迎语，覆盖后台配置 |
| `data-title` | 否 | 窗口标题（公司名），覆盖后台配置 |
| `data-mode` | 否 | 窗口模式（v0.6.2）：`window` 小窗（默认）/ `fullscreen` 全屏 |

优先级：`LeadChat.init` 参数 > `data-*` 属性（二者均为页面端覆盖，仅传入项生效）> 服务端助手 `ui_config` > 后台「系统设置」> 内置默认值。

需要向对话传入宿主业务上下文（页面、订单号、登录用户等）时，使用 v0.4 的 Embed API：

```html
<script>
  window.LeadChat = window.LeadChat || [];
  window.LeadChat.push(["init", {
    assistant: "support",
    mode: "fullscreen",
    context: { page: location.pathname, order_id: "O-009" }
  }]);
</script>
<script src="https://chat.example.com/widget/leadchat.min.js?v=0.6.4"></script>
```

运行期可随时调用 `LeadChat.setContext({...})` 替换上下文、`LeadChat.updateContext({...})` 合并更新（如 SPA 路由切换），详见 README「嵌入任意 Web 系统」。

挂件交互（v0.6.2）：

- **小窗 / 全屏双模式**：聊天窗标题栏右侧全屏按钮可切换；`init({ mode: "fullscreen" })`、`data-mode="fullscreen"` 可指定初始模式；`LeadChat.open({ fullscreen: true })` 直接全屏打开；也可用 `LeadChat.setMode(mode)` / `LeadChat.toggleFullscreen()` 运行时控制。访客的模式选择保存在本机。
- **可拖拽**：浮动按钮和小窗标题栏都可拖动（鼠标 / 触摸，Pointer Events），窗口与气泡跟随、自动限制在视口内；位置保存在 `localStorage`，下次打开保持。全屏下不拖拽；清除站点数据即复位。
- 按 `Esc` 收起聊天窗。

快捷问题（v0.6.3）：

- 按助手配置（「多助手 → 编辑助手 → 接待设置」），一行一个、最多 6 条、每条 60 字内，自动去空去重；留空则不显示；
- 访客打开窗口时，问题以胶囊按钮显示在输入框上方，点击即作为该问题发送；只在全新对话中出现（不打扰历史回放），发出第一条消息后自动收起；
- 页面端可用 `init({ questions: ["怎么收费？", "支持私有化部署吗？"] })` 覆盖后台配置（页面端优先），数组同样按 6 条 / 60 字裁剪。

移动端适配（v0.6.3）：

- 手机竖屏（视口宽 ≤480px）聊天窗自动铺满全屏，内部字号 / 间距 / 触摸目标全部按 `vw/vh` 随视口缩放；触屏设备横屏矮窗（视口高 ≤480px）同样铺满；Pad 及更宽视口沿用桌面浮窗；
- 适配刘海屏 / Home 指示条安全区（`env(safe-area-inset-*)`，宿主页面需带 `viewport-fit=cover` 才在全屏 WebView 中生效）；
- 输入框字号在窄屏下不低于 16px 等效，避免 iOS Safari 聚焦自动放大；窗口高度使用 `100dvh`，软键盘弹起时跟随可视高度；
- 窄屏下隐藏全屏切换按钮（窗口本就铺满）、开窗时隐藏浮动按钮；触屏端打开窗口不自动聚焦输入框（不强制弹键盘）；消息区滚动不带动宿主页面。

客户端事件（v0.6.4）：

- `LeadChat.on(event, cb)` 订阅、`LeadChat.off(event, cb)` 取消；脚本加载前可用队列 `LeadChat.push(["on", "event", cb])`；事件名 `"*"` 表示订阅全部（回调第二参数为事件名）。
- 事件：`conversation.created`（首次拿到对话 ID，回调 `{conversationId, assistantId}`）、`message.sent`（`{message}`）、`reply.received`（回调参数即完整响应：`reply`/`sources`/`data_captured`/`data_type` 等）、`data.collected`（`{dataType, conversationId}`）、`window.open`、`window.close`。
- 访客端感知不到服务端事件（如闲置超时关闭、其他端操作）；服务端到业务系统的集成请用下节的 Webhook。

挂件其他行为：

- 对话记录保存在浏览器 `localStorage`，刷新页面不丢失
- 欢迎气泡每会话弹一次，关闭后本会话不再出现

## 四、后台配置项（系统设置页）

> 本页只保留全局项：AI 话术（公司名/业务描述/全局提示词）与挂件默认皮肤（主题色/图标/位置）。默认助手的采集、欢迎语、自动弹出与独立外观均在「多助手 → 编辑默认助手」中配置。

| 配置项 | 说明 |
|--------|------|
| 公司名称 | 自动填入话术（同时作为挂件默认标题）；新建助手时模板中的公司名会直接替换成该值 |
| 业务描述 | 告诉 AI 你的业务与系统是做什么的；新建助手时模板中的业务描述会直接替换成该值 |
| 系统提示词 | AI 的人设与回答规则。默认话术由上面两项自动生成；开启「自定义话术」后可使用 `{company_name}`、`{business_description}` 变量，界面会显示变量当前值 |
| 主题色 | 所有助手未自定义时继承的挂件默认主色调 |
| 按钮图标 | 挂件默认按钮图标：预设点选或上传 PNG / JPG / SVG（≤200KB） |
| 位置 | 挂件默认位于页面右下角或左下角 |

> 欢迎语、弹出文案、自动弹出延迟、信息采集与采集引导话术均已按**助手**配置：在「多助手」中编辑对应助手（含带「默认」标签的默认助手）即可。默认不自动弹出问候气泡。
>
> 升级说明：旧版「系统设置」保存时会把界面默认的 3 秒自动弹出一并写库；升级到 v0.6.1 后启动时会自动清除恰好为 3 秒的旧记录（恢复为不弹出），你手动设置过的其他秒数不受影响。需要自动弹出时，到助手的「接待设置」里填写秒数。
> 新建/编辑助手时，话术编辑框里展示的始终是替换后的**真实文本**（即 AI 实际收到的内容），不会出现 `{company_name}` 之类的占位符；只有「系统设置 → 自定义话术」里的全局模板保留变量，以便修改公司信息后全局生效。

### 系统提示词写作建议

```
你是{company_name}的AI助手，嵌入在用户正在使用的 Web 系统中。

你的职责：
1. 准确、专业地回答用户关于{business_description}的问题
2. 需要用户提供信息才能继续处理时，一次只自然地追问一项关键信息
3. 始终保持友好、有帮助的态度

回答规则：
- 优先基于【参考资料】回答，不要编造信息
- 如果参考资料中没有相关信息，诚实告知用户
- 回答要简洁、有条理，每次不超过200字
```

> RAG 检索结果会自动以【参考资料】段落注入，无需在提示词中重复说明。

## 五、多助手与业务数据

一个 LeadChat 实例可托管多个助手（可配置 AI Assistant），分别嵌入不同页面/系统。在后台「多助手」页管理，接口详见 [API.md](API.md)。

### 1. 场景模板

新建助手时按场景模板预填全部配置，可再手工调整：

| 场景 | 用途 | 默认采集 |
|------|------|----------|
| `general` 通用问答 | 兜底场景，默认助手 | 仅答疑（ask / custom），不配字段 |
| `support` 售后客服 | 售后/工单页面 | 收集订单号、问题类型等工单信息（ticket） |
| `internal` 内部 Copilot | 内部系统嵌入 | 仅答疑，不主动收集（ask 模式） |
| `requirement` 需求收集 | 需求/报名类页面 | 必填需求描述，姓名/电话为可选（requirement） |
| `sales` 销售线索 | 营销/售前页面（仅为场景之一，置末；默认不启用） | 收集姓名、电话等销售线索（lead），统一落 collected_data |

### 2. 采集模式与数据类型

- `collect`（主动收集）：助手在对话中自然收集业务字段，必填项齐全后自动落库到「采集数据」，对话继续不打断；落库后同一会话默认不重复采集。
- `ask`（仅答疑）：不主动收集任何数据，纯问答场景。
- 数据类型：`lead`（线索）/ `ticket`（工单）/ `requirement`（需求）/ `appointment`（预约）/ `custom`（自定义）。

### 3. 业务字段

驱动采集器与质量校验的字段定义，支持六种类型：

| 类型 | 说明 | 校验 |
|------|------|------|
| `string` | 短文本 | 非空 |
| `text` | 长文本 | 非空 |
| `number` | 数字 | 数字格式 |
| `phone` | 电话 | 手机号/区号电话格式 |
| `email` | 邮箱 | 邮箱格式 |
| `enum` | 枚举 | 值必须在 `options` 列表内 |

字段 key 仅接受小写字母/数字/下划线，会自动规范化（大写转小写、`-` 转 `_`、重名去重）。字段在每个助手的编辑抽屉中配置；默认助手开箱为纯问答、零字段。

### 4. 业务上下文（Web Context）

嵌入方通过 Embed API（`LeadChat.init({ context })` 或运行期 `LeadChat.setContext()`）传入宿主上下文（如 `order_id`、`plan`、登录用户 ID）。

挂件默认还会自动附带当前页面信息，无需宿主额外配置：

- `page_url`：当前页面完整地址（去掉 `#` 锚点与 token / password / session / api_key / OAuth code 等敏感查询参数）；
- `page_title`：页面标题；
- `page_referrer`：来源页面（同样去掉 `#` 锚点与敏感查询参数）；
- 宿主传入的同名键会覆盖自动值；设置 `autoContext: false` 或 `data-auto-context="false"` 可完全关闭自动采集；
- SPA 路由切换后可调用 `LeadChat.updateContext({ ... })` 合并更新，`null` 表示移除某个键；`clearContext()` 清空宿主上下文；`getPageContext()` 只读查看自动采集结果。

安全规则：

- 仅接受扁平的标量键值（字符串/数字/布尔），嵌套对象、数组一律拒绝；
- 最多 20 个键，键 ≤50 字符，单个值 ≤500 字符，整个上下文 ≤4000 字符；
- 键名不允许控制字符、换行、冒号、方括号等可伪造上下文结构或指令格式的字符；
- 密码、密钥、Token、Cookie、Session、银行卡号等敏感键一律拒绝，即使未配置白名单；
- 值会移除零宽字符与控制字符，并把换行/制表符折叠为空格，防止用多行文本伪造指令；
- `page_url` / `page_referrer` / `referrer` 会去掉 hash 与敏感查询参数（token、password、session、api_key、OAuth code 等），非 http/https 协议直接丢弃；
- 仅当助手配置了上下文白名单（`allowed_fields`）时按白名单过滤；白名单为空数组表示不限制。填写白名单时，自动页面字段（`page_url` / `page_title` / `page_referrer`）也需要加入白名单才会生效；
- 清洗后的上下文以独立段落注入 Prompt，值使用 JSON 转义，并明确声明为不可信数据而非系统指令；常见键（页面 URL、标题、订单号、用户 ID 等）会转成中文标签；不会写入采集数据；
- 上下文生命周期随对话结束清理：手动关闭对话或闲置自动关闭时 `context_json` 会被清空；宿主显式传入空对象会清除此前保存的上下文，不传则保留旧值但不注入本轮 Prompt。

### 5. 接待设置与挂件外观（每个助手独立）

每个助手都有自己的「接待设置」与「挂件外观」，留空项继承「系统设置」中的全局默认：

| 分组 | 配置项 | 留空时 |
|------|--------|--------|
| 接待设置 | 欢迎语（访客打开窗口的首条消息） | 使用内置默认欢迎语 |
| 接待设置 | 自动弹出延迟（秒） | **不自动弹出**；填大于 0 的秒数才弹 |
| 接待设置 | 弹出气泡文案 | 与欢迎语一致 |
| 接待设置 | 快捷问题（一行一个，最多 6 条） | **不显示** |
| 事件推送 | Webhook 开关 + 接收地址（仅 http/https） | **关闭** |
| 事件推送 | 订阅事件勾选（一个不勾＝全部） | 全部 4 类事件 |
| 采集 | 引导话术（collect 模式追问语气） | 使用内置默认引导话术 |
| 挂件外观 | 窗口标题 | 公司名称 |
| 挂件外观 | 主题色 / 按钮图标（预设或上传）/ 右下角·左下角 | 继承「系统设置」默认皮肤 |

- 默认助手（`default`）同样在「多助手」中编辑；它即嵌入代码不带助手标识时访客看到的全局默认；
- 停用的助手不会服务请求，挂件与消息接口会自动回退到当前默认助手。

事件推送 Webhook（v0.6.4）：

- 按助手在「事件推送 Webhook」区开启：新对话创建、首条访客消息、结构化数据收齐落库、对话结束（手动/闲置超时）四类事件，以 JSON POST 到填写的地址；
- 每个事件信封带 `evt_` 前缀的唯一 ID，接入方应做幂等去重；接收端返回非 2xx 或网络超时会按 1s / 4s / 10s 退避自动重试（最多 4 次尝试），投递状态全程留痕（管理端查询接口见 [API.md](API.md)，界面化追踪页在后续版本提供）；
- 进程重启后未完成的投递会自动恢复；当前版本暂无签名，建议在 URL 中携带不可猜测的 token 或走内网链路校验来源，HMAC 签名在 v0.9 提供。

#### 模型与知识库范围（v0.6.4）

- **对话模型**：助手编辑抽屉的「对话模型」可选择「继承全局（当前激活模型）」或固定某个已配置模型；指定模型被删除/不存在时，运行时自动回退全局激活模型。
- **知识库范围**：`inherit`（默认）检索「全局共享文档 + 本助手专属文档」；`only` 仅检索本助手专属文档（适合内部 Copilot 等需要隔离的场景）。
- **文档归属**：在「知识库」页上传时选择「文档归属」，留空即全局共享；历史文档升级后全部视为全局共享。检索在单集合内按文档元数据过滤，无需为每个助手单独建索引。

### 6. 一套 LeadChat 服务多个网站 / 系统

每个助手都有独立嵌入代码，后台「多助手」列表点「嵌入代码」即可复制：

```html
<!-- 默认助手（不带标识） -->
<script src="https://chat.example.com/widget/leadchat.min.js?v=0.6.4"></script>

<!-- 售后助手（带 data-assistant 标识，任意网站嵌入都使用该助手及其专属外观/接待） -->
<script src="https://chat.example.com/widget/leadchat.min.js?v=0.6.4" data-assistant="support"></script>
```

因此：不同网站可以嵌不同助手（官网用销售助手、售后系统用客服助手、内网用内部 Copilot），也可以多个网站共用同一个助手；标识无效或助手已停用时自动回退默认助手。
