# LeadChat

**中文** | [English Documentation](README_EN.md)

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg" alt="License: Apache 2.0"/></a>
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-0.110+-green.svg" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/docker-ready-green.svg" alt="Docker"/>
  <img src="https://img.shields.io/badge/version-0.7.2-orange.svg" alt="Version"/>
</p>

**一行代码嵌入任何 Web 系统，用对话连接用户与业务。**

LeadChat 是一个开源的 Web AI 助手（Web AI Interaction Layer）：官网、SaaS 控制台、内部系统、电商页面，任何 Web 应用加一行脚本，就有一个能基于你的资料回答问题、并（可选地）把对话中的业务信息结构化保存下来的 AI 助手。默认助手开箱即纯问答，不采集任何信息；售后工单、需求收集、预约报名等都是场景配置，销售线索（Lead Generation）也只是可选场景之一，产品本身不绑定具体业务。

## 使用场景

默认的 General Assistant 只做一件事：用户提问，AI 回答。有需要时，再按场景为助手开启字段采集：

1. **Website AI Assistant** — 官网产品问答、资料查询（默认场景，纯问答）
2. **Customer Support** — 售后咨询，收集订单号、问题类型生成工单
3. **Internal Copilot** — 员工查询业务知识、流程制度
4. **Customer Portal Assistant** — 客户门户/自助系统里的业务助手
5. **Requirement Collection** — 售前咨询中结构化收集用户需求
6. **Lead Generation** — 营销页面在对话中收集联系方式（`data_type=lead`，可选场景，默认关闭）

由 [西安栈上月明软件科技有限公司](https://zsoftym.com) 开源维护。

---

## 为什么是 LeadChat

把 AI 接进一个已有 Web 系统，通常要自己写聊天窗、对话接口、RAG、提示词、数据落库和模型对接。LeadChat 把这些收敛成一个可嵌入层：

- **一行代码嵌入**：单文件挂件，无运行时依赖，Shadow DOM 样式隔离，后端地址自动推导；
- **可配置 AI Assistant**：通用问答、售后客服、内部 Copilot、需求收集、销售线索等场景各是一个 Assistant，独立配置话术、采集字段、上下文白名单与外观，各自有独立嵌入代码；
- **RAG 知识库**：上传产品文档，AI 基于真实资料回答并附引用来源；文档可全局共享或归属指定助手，按助手隔离检索范围；
- **业务数据交互（Business Data）**：Assistant 可以根据场景，选择性理解和沉淀对话中的结构化业务信息——姓名、电话、订单号、问题类型、预算等，字段类型与必填规则由你定义；LLM 在对话中自然抽取，缺什么追问什么，收齐后静默落库，全程不需要表单；
- **宿主业务上下文（Web Context）**：挂件默认自动附带当前页面 URL / 标题 / 来源页（自动去除 token 等敏感查询参数），宿主也可通过 `context` 传入记录 ID、用户套餐等扁平上下文，让回答贴合当下场景；支持运行时合并、清空与 SPA 路由切换；服务端白名单、敏感键拦截、URL 脱敏、长度上限与不可信数据声明共同约束注入面，对话结束后自动清理上下文；
- **两种交互模式**：ASK（纯问答，默认）与 COLLECT（按配置采集结构化业务数据）。

## 特性

### 助手与业务连接

- **可配置 AI Assistant** — 内置通用问答 / 售后客服 / 内部 Copilot / 需求收集 / 销售线索 5 个场景模板（销售线索置末，仅为场景之一）。一个后端可以为不同页面、不同业务系统挂载不同助手，话术、采集字段、上下文白名单、外观各自独立配置；默认 General Assistant 不带任何采集字段
- **业务字段（Business Fields）** — string / text / number / enum / phone / email 六种字段类型，必填规则自定义；LLM 每轮对话自动抽取，带质量门禁（电话位数、邮箱格式、占位词/否定词过滤），不编造信息；字段不齐时自然追问
- **采集数据统一落库（Collected Data）** — lead / ticket / requirement / appointment / custom 五种数据类型统一存入 collected_data 一张表
- **Web Context 注入** — 挂件自动附带 `page_url` / `page_title` / `page_referrer`，宿主可通过 `LeadChat.init({ context })` 或运行期 `setContext/updateContext` 补充业务上下文；白名单过滤后以业务上下文段落注入 Prompt，常见键使用中文标签；仅接受扁平标量值，嵌套或超长自动拒绝；`autoContext: false` 可关闭自动页面采集
- **对话生命周期** — 闲置自动结束（阈值可配）、手动结束、删除时自动解绑采集数据
- **事件推送（Webhook）** — 按助手配置把新对话 / 首条消息 / 数据收齐 / 对话关闭事件以 JSON POST 到业务系统，事件订阅可选、失败指数退避重试、投递全程留痕；事件信封带唯一 ID 供幂等去重

### 对话与知识

- **流式对话（SSE）** — 回复逐 token 呈现；代理不支持时自动降级普通请求，非流式接口保留
- **Markdown 渲染** — AI 回复中的标题、加粗、列表、引用、表格、行内/代码块在挂件与后台对话记录中直接排版（先转义后格式化，防注入）
- **RAG 知识库** — 支持 PDF / DOCX / TXT / MD，自动解析、切片、向量化（ChromaDB），回答附带引用来源；内置本地 Embedding 模型，零配置、零额外 API 成本；文档可全局共享或指定归属助手，助手可选择「全局 + 专属」或「仅专属」知识范围（v0.6.4）；检索采用「向量 + BM25 关键词」混合召回并按 RRF 融合，专有名词与精确词也能命中，无需 Elasticsearch 等额外服务；可选接入 HTTP Rerank API 对候选重新排序，未配置或调用失败时自动回退 RRF（v0.7.3）；检索可按文档元数据过滤：文件类型、文件名模糊匹配、归属助手、全局共享、上传日期范围（v0.7.4）；引用编号与 Prompt 中的 `[n]` 对齐，挂件可展开查看片段与相关度，调试接口返回检索 trace（v0.7.7）；参考来源是否向访客展示可按助手开关，关闭后挂件不显示来源、Prompt 不再要求标注引用，后台对话记录仍保留（v0.7.8）
- **主动触达** — 每个助手可独立配置欢迎语与定时自动弹出的引导气泡（文案与延迟均可配，默认不自动弹出）

### 挂件

- **一行代码嵌入** — 单文件原生 JS（约 50KB），无运行时依赖；内置安全 Markdown 渲染器
- **Embed API** — `LeadChat.init({ assistant, context, theme, mode, ... })` 程序化接入，支持脚本加载前队列调用；旧 `data-*` 属性写法继续兼容
- **小窗 / 全屏双模式** — 标题栏一键切换全屏，支持 `data-mode` 与 API 指定；访客选择本机记忆
- **可拖拽** — 浮动按钮和小窗标题栏均可自由拖动（鼠标/触摸），自动贴边不出屏，位置本机记忆
- **快捷问题** — 每个助手可配置常见问题，访客打开窗口一键提问；只在全新对话里出现，发出第一条消息后自动收起
- **移动端适配** — 手机竖屏自动全屏铺满、触屏横屏矮窗同样铺满，内部尺寸按 vw/vh 随视口缩放；适配刘海屏安全区、iOS 输入框防聚焦缩放与软键盘（dvh），Pad 沿用浮窗布局
- **可配置外观** — 主题色、按钮图标（5 个预设加自定义上传）、位置、标题、欢迎语；每个助手可独立覆盖
- **悬浮色自动计算** — 悬浮色由主题色经 HSL 算法生成（亮色加深、深色提亮）
- **Shadow DOM 隔离** — 与宿主页面样式互不污染

### 后台与部署

- **Vue3 + Ant Design Vue 管理后台** — 仪表盘、助手管理、对话记录、知识库、采集数据、系统设置；前端依赖全部本地化，内网/离线可用
- **嵌入兼容** — 旧 `data-*` 属性与无 assistant_id 的挂件请求继续支持
- **多模型支持** — OpenAI / DeepSeek / 通义千问 / 智谱 / Ollama 本地模型 / 任意 OpenAI 兼容接口（基于 LiteLLM 统一接入）
- **IM 渠道接入** — 企业微信自建应用接入：回调验签解密、消息去重、外部会话映射、密钥加密存储、独立启停、健康检查与失败日志；用户在企业微信提问，回答原路返回
- **消息通知** — 每个助手可将「首条访客消息 / 数据收齐」推送到企业微信；复用「渠道接入」的自建应用配置，事务提交后异步发送、失败自动重试，不阻塞对话
- **Docker 部署** — 数据卷加模型缓存卷持久化，重建容器不丢数据、不重复下载模型
- **双数据库** — SQLite 零配置开箱，PostgreSQL 通过环境变量切换

## 架构

### 总体架构

LeadChat 在宿主系统与 AI/数据能力之间充当一个 Web AI 交互层：

```
┌────────────────────────────────────────────────────────────────┐
│  官网 · SaaS 控制台 · 内部系统 · H5 · 电商页面（任何 Web 应用）      │
│                                                                  │
│  <script src="…/leadchat.min.js"></script>                       │
│  LeadChat.init({ assistant: "support", context: { order_id } })  │
└──────────────────────────────────┬───────────────────────────────┘
                                   │ HTTP / JSON（CORS 可配）
┌──────────────────────────────────▼───────────────────────────────┐
│            Web AI Embed（原生 JS · 单文件 · Shadow DOM）           │
│   浮动按钮 / 欢迎气泡 / 聊天窗 / 主题算法 / Embed API / Context     │
└──────────────────────────────────┬───────────────────────────────┘
                                   │
┌──────────────────────────────────▼───────────────────────────────┐
│                    FastAPI 后端（async）                          │
│                                                                   │
│   ┌──────────────────────── Assistant 层 ─────────────────────┐  │
│   │ Instructions（话术） · Business Fields · Context 白名单    │  │
│   │ Collect 配置(ask/collect · data_type) · UI 覆盖            │  │
│   │ 通用 / 售后 / 内部 / 需求 / 销售线索 —— 默认助手纯问答继承全局 │  │
│   └───────┬───────────────────────────┬───────────────────────┘  │
│           │                           │                          │
│   ┌───────▼────────┐         ┌────────▼─────────┐  ┌───────────┐  │
│   │ 对话引擎        │         │ 业务数据交互层     │  │ Admin API │  │
│   │ RAG 检索        │         │ 字段抽取/质量门禁  │  │ 助手 CRUD │  │
│   │ Context 注入    │         │ 缺字段自然追问     │  │ 采集数据  │  │
│   └───────┬─────────┘         └────────┬─────────┘  └───────────┘  │
│           │                            │                           │
│   ┌───────▼──────┐ ┌───────────────────▼──────────────────────┐    │
│   │  ChromaDB    │ │  SQLAlchemy (async)                      │    │
│   │  向量 + BM25  │ │  assistants / business_fields /          │    │
│   │  RRF 融合     │ │  collected_data / conversations / msgs   │    │
│   └──────────────┘ │  SQLite / PostgreSQL                    │    │
│                    └──────────────────────────────────────────┘    │
└──────────────────────────────────┬─────────────────────────────────┘
                                   │ LiteLLM 统一接入
                ┌──────────────────┼──────────────────┐
                ▼                  ▼                  ▼
       OpenAI/DeepSeek        通义/智谱/GLM        Ollama 本地模型
```

### 一次对话的流程

```mermaid
sequenceDiagram
    participant V as 访客（挂件）
    participant B as FastAPI 后端
    participant K as ChromaDB 知识库
    participant L as LLM（DeepSeek/OpenAI/…）

    V->>B: POST /api/chat/message（assistant_id + context + 消息）
    B->>B: 解析 Assistant（缺省回退默认助手）+ Context 白名单清洗
    B->>K: 语义检索 top-k 知识片段
    B->>B: 组装 Instructions + 业务上下文 + RAG + 采集引导
    B->>L: 补全请求（RAG 上下文 + 字段抽取指令）
    L-->>B: 回答正文 + 抽取到的字段
    B->>B: 按字段类型做质量门禁 → 更新会话草稿
    alt 必填字段收齐（collect 模式）
        B->>B: 写入 CollectedData（lead/ticket/requirement/… 统一表）
        B-->>V: 回答 + 自然确认（"已为您记录…"）
    else 仍有缺失（仅 collect 模式）
        B-->>V: 回答 + 一次只问一个字段（"方便告诉我您的订单号吗？"）
    end
```

### 技术栈

| 层 | 技术 |
|---|---|
| 后端框架 | Python 3.11 · FastAPI · SQLAlchemy 2.0 (async) |
| 数据库 | SQLite（aiosqlite，默认）/ PostgreSQL（asyncpg） |
| 向量库 | ChromaDB（内置 ONNX MiniLM 本地 Embedding） |
| 模型接入 | LiteLLM（OpenAI / DeepSeek / Qwen / GLM / Ollama / 自定义） |
| 聊天挂件 | 原生 JavaScript · Shadow DOM · 无构建依赖 |
| 管理后台 | Vue 3 · Ant Design Vue 4 · Axios（全部本地化，无 CDN） |
| 部署 | Docker · Docker Compose |

## 快速开始

代码仓库（三个平台内容同步，国内网络可用 Gitee / AtomGit）：

| 平台 | 地址 |
|---|---|
| GitHub | https://github.com/XingTuLink/LeadChat |
| Gitee | https://gitee.com/XingTuLink/lead-chat |
| AtomGit | https://atomgit.com/XingTuLink/LeadChat |

### Docker 部署（推荐）

```bash
git clone https://github.com/XingTuLink/LeadChat.git
cd LeadChat
docker compose up -d --build
```

零配置即可启动（SQLite + 内置本地 Embedding + 默认后台密码 `admin123`）；需要改密码等默认值时再 `cp .env.example .env` 按需调整。

启动后打开管理后台，在「模型管理」中选择公有或私有模型服务、填写凭证并激活（可先点「测试」验证），挂件才能正常对话。

| 入口 | 地址 |
|---|---|
| 管理后台 | `http://your-server:11999/admin/`（默认密码 `admin123`，可用 `ADMIN_PASSWORD` 覆盖） |
| 挂件演示页 | `http://your-server:11999/widget/demo.html` |

### 嵌入任何 Web 系统

**方式一：一行 script（最简）**

```html
<!-- 默认助手：不带助手标识 -->
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.7.2"></script>

<!-- 指定助手：加 data-assistant 标识即可；后台「多助手」列表每个助手都有可复制的嵌入代码 -->
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.7.2" data-assistant="support"></script>
```

每个助手拥有独立的话术、欢迎语、自动弹出、外观与采集规则（未自定义项继承系统设置）。因此**一个 LeadChat 实例可同时服务多个网站/系统**：不同站点嵌不同助手，或多个站点共用同一助手；标识无效或助手停用时自动回退默认助手。

**方式二：Embed API（指定助手 + 宿主业务上下文，适合 SPA / 业务系统）**

```html
<script>
  // 队列必须在挂件脚本加载前声明；脚本加载后同样的 API 可直接调用
  window.LeadChat = window.LeadChat || [];
  window.LeadChat.push(["init", {
    assistant: "support",                    // 助手 ID（后台创建），省略则用默认助手
    context: {                               // 宿主业务上下文（扁平键值，受白名单约束）
      page: location.pathname,
      order_id: "O-20260917-001",
      plan: "enterprise"
    }
  }]);
</script>
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.7.2"></script>
<script>
  // 运行时也可更新上下文（如 SPA 路由切换后）
  LeadChat.setContext({ page: "/orders/O-002", order_id: "O-002" });
  LeadChat.updateContext({ plan: "pro" });   // 合并式更新；传 null 移除某个键
  LeadChat.open();
</script>
```

不同页面挂不同助手：售后页用 `assistant: "support"`，内部系统用 `"internal"`，营销页也可以挂销售线索助手，一个后端同时服务多个场景；不指定时使用默认助手（可在「多助手」中配置其采集与接待）。

**LeadChat API**

| 方法 | 说明 |
|---|---|
| `LeadChat.init(options)` | 初始化；脚本加载前用队列调用，加载后直接调用 |
| `LeadChat.setContext(ctx)` | 替换业务上下文（每轮消息上送，服务端按白名单过滤） |
| `LeadChat.updateContext(patch)` | 合并式更新上下文，`null` / `undefined` 表示移除该键（v0.7.5） |
| `LeadChat.clearContext()` | 清空宿主业务上下文（自动页面上下文仍可按开关采集） |
| `LeadChat.getContext()` | 读取当前宿主上下文 |
| `LeadChat.getPageContext()` | 读取挂件自动采集的页面上下文（只读，便于排查） |
| `LeadChat.open(options?)` | 打开聊天窗；可传 `{ mode: "fullscreen" }` 或 `{ fullscreen: true }` 以全屏打开 |
| `LeadChat.close()` | 收起聊天窗 |
| `LeadChat.setMode(mode)` | 切换窗口模式：`"window"` 小窗 / `"fullscreen"` 全屏 |
| `LeadChat.toggleFullscreen()` | 在小窗 / 全屏之间切换 |
| `LeadChat.on(event, cb)` / `LeadChat.off(event, cb)` | 订阅 / 取消订阅挂件客户端事件（v0.6.4，支持脚本加载前队列 `["on", event, cb]`；`"*"` 订阅全部） |

`init` 参数：`assistant`（ID 字符串或 `{ id }`）、`context`、`autoContext`（默认 `true`；设为 `false` 关闭页面 URL/标题/来源自动采集，也可用 `data-auto-context="false"`）、`api`、`theme`、`position`、`title`、`welcome`、`icon`、`questions`（快捷问题字符串数组，覆盖后台配置）、`mode`（`"window"` / `"fullscreen"`，也可写 `fullscreen: true`）。

客户端事件（v0.6.4）：`conversation.created`（首次拿到对话 ID）、`message.sent`（访客消息发出）、`reply.received`（一轮回复完成，回调参数即完整响应）、`data.collected`（结构化数据收齐）、`window.open` / `window.close`。业务系统集成（尤其需要服务端才知道的对话关闭事件）请使用后台按助手配置的 **Webhook**，见 [docs/API.md](docs/API.md)。

**窗口模式与拖拽（v0.6.2）**

- **小窗 / 全屏**：聊天窗标题栏右侧新增全屏按钮，访客可一键把窗口铺满整个浏览器；选择会记在本机，下次打开保持。宿主也可用 `data-mode="fullscreen"` 或 `init({ mode: "fullscreen" })` 指定初始模式。移动端（≤480px）小窗本身即全屏展示。按 `Esc` 可收起窗口。
- **拖拽**：浮动按钮和小窗标题栏都可以拖动，窗口、气泡自动跟随并不超出屏幕边缘；松手后位置记在本机，下次打开仍在原处（清浏览器缓存即复位）。全屏模式下不可拖拽。

**快捷问题（v0.6.3）**

在「多助手 → 编辑助手 → 接待设置」里配置，一行一个，最多 6 条（每条 60 字内，自动去空去重）；留空则不显示。访客打开窗口时问题以胶囊按钮出现在输入框上方，点击即作为该问题发送。只在**全新对话**中出现——有历史消息回放时不打扰，发出第一条消息后自动收起。宿主也可用 `init({ questions: [...] })` 在页面端覆盖（页面端优先于后台配置）。

**旧版 data-* 属性（继续支持）**

挂件会从自身脚本地址自动推导后端根地址，同域部署（含 `/leadchat/` 等子路径反代）可省略 `data-api`；新增 `data-assistant` 指定助手：

| 属性 | 说明 | 默认 |
|---|---|---|
| `data-api` | 后端地址；同域（含子路径）部署可省略 | 自动推导 |
| `data-assistant` | 助手 ID | `default`（纯问答） |
| `data-theme` | 主题色（强制指定，优先于后台配置） | 后台配置 |
| `data-position` | 按钮位置：`right` / `left` | 后台配置 |
| `data-icon` | 按钮图标：`chat` / `message` / `headset` / `spark` / `smile` | 后台配置 |
| `data-title` | 窗口标题 | 公司名 |
| `data-welcome` | 欢迎语 | 后台配置 |
| `data-mode` | 窗口模式：`window` 小窗 / `fullscreen` 全屏 | `window` |

> 挂件 URL 上的 `?v=x.y.z` 用于缓存治理：服务端升级后，客户网站自动拿到新版挂件。

### 本地开发（不用 Docker）

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload --port 11999
```

无需 `.env` 即可启动（默认密码 `admin123`）；本地非 Docker 运行时，知识库首次上传会自动下载内置 Embedding 模型（约 80MB，也可提前放到 `~/.cache/chroma/onnx_models/`），Docker 镜像则已内置。

## 支持的大模型

在后台「模型管理」中按「公有模型 / 私有模型」两组选择，支持多个模型在线切换：

| 分组 | 服务 | 模型示例 | 说明 |
|------|------|---------|------|
| 公有模型 | DeepSeek | `deepseek-chat` / `deepseek-v4-pro` | 性价比高 |
| 公有模型 | OpenAI | `gpt-5.4-mini` / `gpt-5.4-nano` | |
| 公有模型 | 通义千问 | `qwen-plus` / `qwen3.8-max` | 阿里云百炼，`qwen-plus` 自动指向最新版 |
| 公有模型 | 智谱 | `glm-4.7-flash` / `glm-5.3` | `glm-4.7-flash` 免费 |
| 私有模型 | Ollama | `qwen3.5` / `gpt-oss:20b` | 完全本地；容器内端点填 `http://host.docker.internal:11434` |
| 私有模型 | OpenAI 兼容服务 | 任意兼容模型 | vLLM / 内网网关等，需填写接口端点 |

Embedding 使用内置本地模型（all-MiniLM-L6-v2），随镜像分发、离线可用、零 API 成本，数据不出服务器，无需任何配置。

## 管理后台

- **仪表盘** — 今日/累计对话、采集数据、消息、文档统计
- **模型管理** — 公有/私有模型服务分组选择，添加多个对话模型，连通性测试，在线切换立即生效
- **助手管理** — 按场景模板新建助手、Instructions 编辑、采集模式（ask/collect）与数据类型、业务字段编排、上下文白名单、外观覆盖；一键生成两种嵌入代码
- **对话记录** — 完整聊天过程、AI 引用的知识来源、对话详情抽屉；支持结束/删除
- **知识库** — 拖拽上传（两阶段进度：传输百分比 → 解析向量化中），自动切片向量化
- **采集数据** — 各助手采集的结构化数据（工单/需求/预约/自定义/线索），按类型与助手筛选、状态流转
- **系统设置** — 全局默认：公司信息、系统提示词、挂件默认皮肤（主题色/图标/位置）；欢迎语、自动弹出（默认关闭）与信息采集均按助手在「多助手」中独立配置

## 核心配置

完整说明见 [docs/CONFIG.md](docs/CONFIG.md)。对话模型在后台「模型管理」配置，环境变量中不再包含模型密钥。

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `ADMIN_PASSWORD` | `admin123` | 后台管理密码，正式部署建议覆盖 |
| `DATABASE_URL` | SQLite | 换 PostgreSQL：`postgresql+asyncpg://user:pass@host:5432/leadchat` |
| `CORS_ORIGINS` | `*` | 允许跨域来源 |
| `CONVERSATION_TIMEOUT_MINUTES` | `30` | 对话闲置自动结束阈值，`0` 关闭 |
| `BRANDING_FOOTER_ENABLED` | `true` | 品牌页脚，设 `false` 关闭 |

## 构建与二次开发

```
LeadChat/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI 入口（静态资源挂载、缓存策略）
│   │   ├── config.py        # 环境变量配置
│   │   ├── database.py      # async 数据库
│   │   ├── models/          # assistant / conversation / message / knowledge / config
│   │   ├── schemas/         # Pydantic 模型
│   │   ├── routers/         # auth / chat / assistants / collected_data / knowledge / config
│   │   └── services/        # assistant_store / business_fields / context / chat_engine
│   │                        # data_collector / llm / rag / document / config_store
│   └── requirements.txt
├── widget/
│   ├── src/                 # api / md / ui / chat / embed / styles
│   ├── build.js             # 构建脚本（无 npm 依赖）
│   └── dist/leadchat.min.js # 产出的单文件挂件
├── admin/index.html         # 管理后台（Vue3 + antd，单文件）
├── docs/                    # 部署 / 配置 / API 文档
├── Dockerfile / docker-compose.yml
├── VERSION                  # 版本号唯一来源
└── .env.example
```

### 后端开发

```bash
cd backend && uvicorn app.main:app --reload --port 11999
# 交互式 API 文档：http://127.0.0.1:11999/docs
```

### 挂件开发与构建

修改 `widget/src/` 后重新拼接为单文件（无需 npm install）：

```bash
cd widget
node build.js        # 产出 dist/leadchat.min.js
node --check dist/leadchat.min.js
```

> 修改挂件后记得同步升级 demo 页和后台嵌入代码里的 `?v=x.y.z`，避免浏览器缓存旧版。

### 管理后台开发

`admin/index.html` 为单文件应用（Vue 3 + Ant Design Vue 通过本地 vendor 目录加载）。Docker 部署方式下，改动后重新构建镜像：

```bash
docker compose up -d --build
```

数据与模型缓存分别在 `./data` 与 `chroma_cache` 卷中，重建不受影响。

### 常用运维命令

```bash
docker compose logs -f          # 实时日志
docker compose restart          # 重启
docker compose down             # 停止（数据保留）
docker compose down -v          # 停止并清除模型缓存卷（数据卷 ./data 保留）
```

## FAQ

**Q：不填 API Key 能用吗？**
能。服务正常启动，AI 回复返回兜底话术；填入 Key 后立即使用真实模型。

**Q：知识库上传"卡住"？**
首次上传需下载本地 Embedding 模型（约 80MB），Docker 部署已通过 `chroma_cache` 卷持久化，重建容器不重复下载；上传过程有两阶段进度提示。

**Q：内网/离线环境能部署吗？**
能。后台前端依赖已全部本地化；Ollama 加本地 Embedding 的组合可以完全离线运行。

**Q：后台改了主题色/图标，挂件没变？**
确认挂件标签没有用 `data-theme`/`data-icon` 强制覆盖（脚本属性优先于后台配置）；正常刷新即可拿到新配置。

## Roadmap

关于版本号：LeadChat 最早是我们自己业务系统里用的内部工具，在内部迭代了多个版本之后才决定开源。所以第一个公开版本直接从 0.5.x 开始，而不是 0.0.1；下面 0.5 之前的条目是内部迭代的记录。

LeadChat 专注于 Web AI Interaction Layer，目标不是做 AI 中台或 Agent 平台，而是让 AI 能低成本、相对安全地进入现有 Web 应用，与用户、知识和业务系统交互。

### 已发布

- [x] v0.1 基础对话 + Web Widget + Docker
- [x] v0.2 RAG 知识库 + 管理后台
- [x] v0.3 在我们自己的官网上线试用了一段时间，根据暴露的问题持续修改优化
- [x] v0.4 可配置助手、业务字段、Collected Data、Web Context、Embed API
- [x] v0.5.x Assistant-first 重构、SSE 流式对话、Markdown 排版等开源前打磨
- [x] v0.6.0 多模型在线切换、厂商化模型管理、内置本地 Embedding
- [x] v0.6.1 正在提高 LeadChat 的易用性：零配置开箱即用、模型服务按公有/私有分组并配真实品牌图标、后台配置傻瓜化
- [x] v0.6.2 挂件交互体验：小窗/全屏双模式、浮动按钮与标题栏可拖拽（位置记忆、自动不出屏）、Esc 收起、Embed API 模式控制
- [x] v0.6.3 快捷问题：按助手配置常见问题，访客打开窗口一键提问；挂件移动端适配（vw/vh、安全区、软键盘）
- [x] v0.6.4 对话事件与 Webhook：按助手配置投递对话生命周期事件（含重试与投递记录）；Embed API 客户端事件订阅；助手独立模型与知识库范围配置
- [x] v0.7.1 企业微信渠道接入与消息通知；混合检索、Rerank、元数据过滤；引用展示与来源开关；上下文安全策略
- [x] v0.7.2 开源协议调整为 Apache License 2.0

### v0.6 — Interaction Experience

- [x] 多模型在线切换
- [x] 快捷问题（Suggested Questions）（v0.6.3）
- [x] 挂件移动端适配（v0.6.3）
- [x] Conversation 事件 + Webhook（v0.6.4：新建/首条消息/数据收齐/关闭，按助手配置、失败重试、投递留痕）
- [x] Embed API 增强（v0.6.4：客户端事件 on/off）
- [x] 助手独立模型与知识库配置（v0.6.4：助手可固定对话模型；知识文档归属助手，按范围检索）
- [x] 挂件交互体验优化（v0.6.2：小窗/全屏双模式、可拖拽）

### v0.7 — Retrieval & Context

- [x] BM25 + 向量混合检索（v0.7.1：SQLite FTS5 二元分词关键词索引 + 向量召回，RRF 融合；无需额外服务，离线可用）
- [x] 消息通知渠道（v0.7.2：企业微信，助手级；首条消息 + 数据收齐，异步重试；复用渠道接入的自建应用配置）
- [x] IM 渠道接入（企业微信自建应用：回调验签解密、消息去重、外部会话映射、密钥加密、启停与失败日志）
- [x] Reranking（v0.7.3：可选 HTTP Rerank API，兼容硅基流动 / Cohere / Jina；未配置或失败自动回退 RRF）
- [x] 按元数据过滤检索（v0.7.4：文件类型 / 文件名模糊 / 归属助手 / 全局共享 / 上传日期范围，检索接口可直接过滤）
- [x] 助手级知识库（v0.6.4：单集合 + 元数据过滤，按「全局 + 专属 / 仅专属」检索）
- [x] Web Context 增强（v0.7.5：挂件自动附带页面 URL / 标题 / 来源，宿主上下文优先；新增 updateContext / clearContext / getPageContext；常见键中文标签）
- [x] 上下文生命周期与安全策略（v0.7.6：敏感键拦截、键名/值清洗、URL token 脱敏、4000 字符预算、不可信数据声明、对话结束清理）
- [x] 检索链路与引用展示增强（v0.7.7：sources 引用编号与 Prompt 对齐、挂件可展开片段与相关度、管理端引用展示、检索 trace）
- [x] 参考来源可见性开关（v0.7.8：按助手控制访客端是否展示来源；关闭后 Prompt 不要求标注引用，后台记录保留）

### v0.8 — Actions & MCP

- [ ] Action / Tool 抽象
- [ ] HTTP / Webhook Action
- [ ] MCP Client，调用 MCP 工具
- [ ] 工具 Schema 与参数校验
- [ ] 工具调用确认与安全策略
- [ ] 助手直接触发业务系统动作

> LeadChat 只作为 MCP / 工具的使用方，不做 MCP Server 平台，也不做工具市场。

### v0.9 — Production Readiness

- [ ] Rate Limit
- [ ] Webhook 签名
- [ ] Prompt Injection 防护增强
- [ ] 工具 / 上下文安全控制
- [ ] Conversation Trace
- [ ] LLM / 检索 / 工具的指标观测
- [ ] Health Check / Metrics
- [ ] 备份 / 迁移 / 恢复
- [ ] 生产部署文档

### v1.0 — Web AI Assistant Foundation

v1.0 不做收费和商业版，目标是形成完整、稳定的开源 Web AI 交互层，覆盖 Assistant、Conversation、Knowledge、混合检索、Web Context、Business Data、Actions、MCP、Webhook、可观测性与安全。

### v1.x — 持续演进

- [ ] 更多 LLM / Embedding 提供方
- [ ] 更多 IM 渠道：飞书（事件订阅 / 长连接）、钉钉（企业内部应用 + Stream）
- [ ] 更多知识来源 Connector
- [ ] 更多 Action / Tool 适配器
- [ ] Workspace 资源隔离
- [ ] 社区贡献的助手模板
- [ ] 更多 Web 框架 / CMS 集成

### 产品边界

LeadChat 不计划成为：

- Agent Runtime / 多 Agent 编排平台
- MCP Server 平台
- A2A 平台
- SaaS 计费 / 支付平台

这些能力留给其他项目或未来的 AI Platform。LeadChat 的边界是：

> Connect AI with users and business systems through the Web.

## 参与贡献

欢迎提交 Issue 与 Pull Request：Fork → 分支 → 提交 → PR。后端改动请确保 uvicorn 能正常启动、核心接口跑通。

- 发现 Bug：[Bug 反馈](https://github.com/XingTuLink/LeadChat/issues/new?template=bug_report.yml)
- 新想法：[功能建议](https://github.com/XingTuLink/LeadChat/issues/new?template=feature_request.yml)

## License

本项目基于 [Apache License 2.0](LICENSE) 开源，© 西安栈上月明软件科技有限公司。

你可以自由使用、修改和分发本项目，包括商业用途；分发时需保留版权声明与许可声明。软件按「现状」提供，不附带任何明示或暗示的担保。
