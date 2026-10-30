# LeadChat

[中文文档](README.md) | **English**

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL%20v3-blue.svg" alt="License: AGPL v3"/></a>
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-0.110+-green.svg" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/docker-ready-green.svg" alt="Docker"/>
  <img src="https://img.shields.io/badge/version-0.6.4-orange.svg" alt="Version"/>
</p>

**Embed an AI assistant into any web system with one line of code — conversational AI that connects users with your business.**

LeadChat is an open-source Web AI Assistant (Web AI Interaction Layer): marketing sites, SaaS consoles, internal tools, e-commerce pages — any web application gets an AI that answers from your documents and, optionally, structures information gathered in conversation. The default assistant is pure Q&A out of the box and captures nothing. Support tickets, requirement intake and appointment booking are scenario configurations; lead generation is likewise just one optional scenario. The product itself is not bound to any particular business.

## Use Cases

The default General Assistant does exactly one thing: users ask, the AI answers. Enable field capture per assistant only when you need it:

1. **Website AI Assistant** — product Q&A and information lookup on marketing sites (default scenario, pure Q&A)
2. **Customer Support** — after-sales questions; capture order ID and issue type to create tickets
3. **Internal Copilot** — employees querying business knowledge and process documentation
4. **Customer Portal Assistant** — an AI assistant inside customer portals and self-service systems
5. **Requirement Collection** — structure user requirements during pre-sales conversations
6. **Lead Generation** — capture contact details in conversation on marketing pages (`data_type=lead`; one optional use case, disabled by default)

Open-sourced and maintained by [Xi'an Zhanshang Yueming Software Technology Co., Ltd.](https://zsoftym.com) (栈上月明).

---

## Why LeadChat

Wiring AI into an existing web system usually means building a chat UI, conversation API, RAG pipeline, prompts, data persistence and model integrations yourself. LeadChat collapses all of that into one embeddable layer:

- **One-line embed**: a single vanilla-JS file, no runtime dependencies, Shadow DOM isolation, automatic API-origin inference;
- **Configurable AI assistants**: general Q&A, customer support, internal Copilot, requirement intake and sales-lead capture are separate Assistants, each with its own instructions, collection fields, context whitelist, look & feel and embed snippet;
- **RAG knowledge base**: upload documents and the AI answers from real materials with cited sources; documents can be shared globally or assigned to a specific assistant, so each assistant retrieves only what it should see;
- **Business data interaction (Business Data)**: depending on the scenario, an Assistant can understand and persist structured business information from the conversation — names, phone numbers, order IDs, issue types, budgets, etc. Field types and required rules are yours to define; the LLM extracts values naturally, asks for missing ones, and stores complete records silently. No forms needed;
- **Host business context (Web Context)**: the widget automatically includes the current page URL, title and referrer (with token-like query parameters stripped), while hosts can pass record IDs, plans and other flat context; runtime merge/clear supports SPA route changes; server-side whitelisting, sensitive-key blocking, URL redaction, length budgets and untrusted-data framing constrain the prompt-injection surface, and context is cleared when the conversation ends;
- **Two interaction modes**: ASK (pure Q&A, the default) and COLLECT (structured data capture per configuration).

## Features

### Assistants & Business Connection

- **Configurable AI assistants** — five built-in scenario templates (general Q&A / support / internal Copilot / requirement intake / sales leads, with sales listed last as just one scenario). One backend can mount different assistants on different pages or systems, each with independent instructions, fields, context whitelist and look & feel; the default General Assistant has no capture fields
- **Business Fields** — six field types (string / text / number / enum / phone / email) with custom required rules; the LLM extracts values every turn with quality gates (phone length, email format, placeholder/negation filtering) and does not fabricate information, following up naturally for missing values
- **Unified Collected Data store** — lead / ticket / requirement / appointment / custom types all go into one `collected_data` table
- **Web Context injection** — the widget automatically sends `page_url` / `page_title` / `page_referrer` (sensitive query parameters stripped), and hosts can add business context via `LeadChat.init({ context })` or `setContext/updateContext` at runtime; whitelisted keys are injected as a business-context block with friendly labels; only flat scalar values are accepted (sensitive keys blocked, oversized values rejected, URLs redacted, 4000-char budget), and context is cleared when the conversation closes; set `autoContext: false` to opt out of automatic page capture
- **Conversation lifecycle** — auto-close after idle timeout (configurable), manual close, automatic unbinding of collected data on deletion, context cleanup on close
- **Webhook events** — per-assistant JSON POST for conversation created / first message / data captured / conversation closed; selectable subscriptions, exponential-backoff retries, full delivery logging; every envelope carries a unique ID for idempotent de-duplication

### Chat & Knowledge

- **Streaming chat (SSE)** — replies render token by token; the widget automatically falls back to plain requests when a proxy blocks SSE, and the non-streaming API stays available
- **Markdown rendering** — headings, bold text, lists, quotes, tables and inline/fenced code in AI replies are formatted in both the widget and the admin conversation viewer (HTML is escaped first — injection-safe)
- **RAG knowledge base** — PDF / DOCX / TXT / MD supported, with automatic parsing, chunking and vectorization (ChromaDB); answers come with cited sources. A built-in local embedding model means zero configuration and zero extra API cost. Documents can be shared globally or assigned to an assistant, and each assistant chooses "shared + own" or "own only" as its knowledge scope (v0.6.4). Retrieval uses hybrid vector + BM25 recall fused by RRF, optional HTTP reranking with automatic fallback (v0.7.3), and metadata filters for file type, filename, ownership and upload date (v0.7.4); citation numbers align with prompt `[n]`, snippets and relevance are expandable in the widget, and the debug endpoint returns a retrieval trace (v0.7.7); source visibility is a per-assistant switch — when off the widget hides sources, the prompt no longer asks for citation markers, and admin conversation records keep them (v0.7.8)
- **Proactive engagement** — welcome message plus a timed auto-popup greeting bubble (copy and delay both configurable)

### Widget

- **One-line embed** — a single vanilla JavaScript file (~50KB) with no runtime dependencies; built-in safe Markdown renderer
- **Embed API** — programmatic setup via `LeadChat.init({ assistant, context, theme, mode, ... })` with a pre-load queue; legacy `data-*` attributes remain supported
- **Windowed / fullscreen modes** — one-click fullscreen from the chat header, `data-mode` and API support; the visitor's choice is remembered locally
- **Draggable** — the floating button and panel header can both be dragged (mouse/touch) with viewport clamping and remembered position
- **Suggested questions** — configure common questions per assistant; visitors ask one with a single click. They only appear in a fresh conversation and collapse once the first message is sent
- **Mobile-ready** — on phones the panel automatically goes full-viewport (portrait and short landscape windows), with inner sizes scaling in vw/vh units; notch safe-area insets, iOS input-zoom prevention and dynamic viewport height (dvh) for the soft keyboard are handled. Tablets keep the floating-panel layout
- **Configurable appearance** — theme color, button icon (5 presets plus custom upload), position, title, welcome message; assistants can override the look independently
- **Automatic hover color** — derived from the theme color via an HSL algorithm (darken light colors, lighten dark ones)
- **Shadow DOM isolation** — no style leakage between the widget and the host page

### Admin & Deployment

- **Vue 3 + Ant Design Vue admin panel** — dashboard, assistants, conversations, knowledge base, collected data, system settings; front-end dependencies are all vendored locally, so it works on intranets / air-gapped networks
- **Embed compatibility** — legacy `data-*` attributes and assistant-less widget requests keep working
- **Multiple LLM providers** — OpenAI / DeepSeek / Qwen (通义千问) / Zhipu (智谱) / local Ollama / any OpenAI-compatible endpoint (unified through LiteLLM)
- **Docker deployment** — persistent data volume and model-cache volume; rebuilding the container loses no data and re-downloads no models
- **Dual databases** — SQLite works out of the box; switch to PostgreSQL via an environment variable

## Architecture

### Overview

LeadChat acts as a Web AI interaction layer between host systems and AI/data capabilities:

```
┌────────────────────────────────────────────────────────────────┐
│  Marketing site · SaaS console · Internal tools · H5 · Shop     │
│                     (any web application)                        │
│                                                                  │
│  <script src="…/leadchat.min.js"></script>                       │
│  LeadChat.init({ assistant: "support", context: { order_id } })  │
└──────────────────────────────────┬───────────────────────────────┘
                                   │ HTTP / JSON (CORS configurable)
┌──────────────────────────────────▼───────────────────────────────┐
│           Web AI Embed (vanilla JS · single file · Shadow DOM)   │
│  Floating button / welcome bubble / chat window / Embed API /    │
│  theme algorithm / Context                                        │
└──────────────────────────────────┬───────────────────────────────┘
                                   │
┌──────────────────────────────────▼───────────────────────────────┐
│                    FastAPI backend (async)                       │
│                                                                   │
│   ┌──────────────────── Assistant layer ─────────────────────┐  │
│   │ Instructions · Business Fields · Context whitelist       │  │
│   │ Collect config (ask/collect · data_type) · UI overrides   │  │
│   │ general / support / internal / requirement / sales        │  │
│   │ — the default assistant inherits global settings         │  │
│   └───────┬───────────────────────────┬──────────────────────┘  │
│           │                           │                          │
│   ┌───────▼────────┐         ┌────────▼─────────────┐ ┌────────┐ │
│   │ Conversation   │         │ Business data         │ │Admin   │ │
│   │ engine + RAG   │         │ interaction layer     │ │ API    │ │
│   │ Context inject │         │ extraction / gates    │ │CRUD    │ │
│   └───────┬────────┘         └────────┬─────────────┘ └────────┘ │
│           │                           │                           │
│   ┌───────▼──────┐ ┌──────────────────▼──────────────────────┐   │
│   │  ChromaDB    │ │  SQLAlchemy (async)                     │   │
│   │  vector      │ │  assistants / business_fields /         │   │
│   │              │ │  collected_data / conversations / msgs  │   │
│   └──────────────┘ │  SQLite / PostgreSQL                    │   │
│                    └──────────────────────────────────────────┘   │
└──────────────────────────────────┬─────────────────────────────────┘
                                   │ via LiteLLM
                ┌──────────────────┼──────────────────┐
                ▼                  ▼                  ▼
       OpenAI/DeepSeek        Qwen/Zhipu/GLM      Ollama local models
```

### End-to-end flow of one conversation

```mermaid
sequenceDiagram
    participant V as Visitor (widget)
    participant B as FastAPI backend
    participant K as ChromaDB knowledge base
    participant L as LLM (DeepSeek/OpenAI/…)

    V->>B: POST /api/chat/message (assistant_id + context + message)
    B->>B: Resolve Assistant (fall back to default) + sanitize context via whitelist
    B->>K: Semantic search for top-k chunks
    B->>B: Assemble Instructions + business context + RAG + collection guide
    B->>L: Completion request (RAG context + extraction instructions)
    L-->>B: Answer text + extracted fields
    B->>B: Per-type quality gates → update per-conversation draft
    alt All required fields collected (collect mode)
        B->>B: Write CollectedData (lead/ticket/requirement/… unified table)
        B-->>V: Answer + natural confirmation ("Got it, I've noted your…")
    else Fields still missing (collect-mode assistants only)
        B-->>V: Answer + ask for exactly one field ("Could you tell me your order number?")
    end
```

### Tech stack

| Layer | Technology |
|---|---|
| Backend framework | Python 3.11 · FastAPI · SQLAlchemy 2.0 (async) |
| Database | SQLite (aiosqlite, default) / PostgreSQL (asyncpg) |
| Vector store | ChromaDB (built-in ONNX MiniLM local embeddings) |
| Model access | LiteLLM (OpenAI / DeepSeek / Qwen / GLM / Ollama / custom) |
| Chat widget | Vanilla JavaScript · Shadow DOM · no build toolchain |
| Admin panel | Vue 3 · Ant Design Vue 4 · Axios (all vendored, no CDN) |
| Deployment | Docker · Docker Compose |

## Quick Start

Code repositories (all three are kept in sync; Gitee / AtomGit work better from mainland China):

| Platform | URL |
|---|---|
| GitHub | https://github.com/XingTuLink/LeadChat |
| Gitee | https://gitee.com/XingTuLink/lead-chat |
| AtomGit | https://atomgit.com/XingTuLink/LeadChat |

### Docker deployment (recommended)

```bash
git clone https://github.com/XingTuLink/LeadChat.git
cd LeadChat
docker compose up -d --build
```

It starts with zero configuration (SQLite + built-in local embeddings + default admin password `admin123`). To override defaults such as the password, run `cp .env.example .env` and adjust as needed.

After startup, open the admin panel, pick a public or private model service under "Models", fill in the credentials and activate the model (use "Test" to verify connectivity first).

| Entry point | URL |
|---|---|
| Admin panel | `http://your-server:11999/admin/` (default password `admin123`, overridable via `ADMIN_PASSWORD`) |
| Widget demo page | `http://your-server:11999/widget/demo.html` |

### Embedding into any web system

**Option 1: one-line script (simplest)**

```html
<!-- Default assistant: no assistant attribute -->
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.6.4"></script>

<!-- Specific assistant: add data-assistant. The admin "Assistants" list gives you a copyable embed code per assistant -->
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.6.4" data-assistant="support"></script>
```

Each assistant has its own prompt, welcome message, auto-popup, appearance and collection rules (unset items inherit global settings). So **one LeadChat instance can serve many websites/systems at once**: different sites can embed different assistants, or share the same one. An unknown or disabled id silently falls back to the default assistant.

**Option 2: Embed API (specific assistant + host context; for SPAs / business systems)**

```html
<script>
  // Declare the queue BEFORE the widget script; the same API works directly after load
  window.LeadChat = window.LeadChat || [];
  window.LeadChat.push(["init", {
    assistant: "support",                    // Assistant ID (created in the admin panel); omit = default
    context: {                               // Host business context (flat key/values, whitelisted server-side)
      page: location.pathname,
      order_id: "O-20260917-001",
      plan: "enterprise"
    }
  }]);
</script>
<script src="http://your-server:11999/widget/leadchat.min.js?v=0.6.4"></script>
<script>
  // Context can be updated at runtime (e.g. after SPA route changes)
  LeadChat.setContext({ page: "/orders/O-002", order_id: "O-002" });
  LeadChat.updateContext({ plan: "pro" });   // merge; pass null to remove a key
  LeadChat.open();
</script>
```

Mount different assistants on different pages: `support` on after-sales pages, `"internal"` on internal systems, and a sales-lead assistant on marketing pages if you need one — one backend serves every scenario; with no assistant specified, the default assistant is used (its collection and reception settings are editable in the assistant list).

**LeadChat API**

| Method | Description |
|---|---|
| `LeadChat.init(options)` | Initialize; queue the call before the script loads, or call directly afterwards |
| `LeadChat.setContext(ctx)` | Replace business context (sent on every message, filtered by the server whitelist) |
| `LeadChat.updateContext(patch)` | Merge context updates; `null` / `undefined` removes a key (v0.7.5) |
| `LeadChat.clearContext()` | Clear host context (automatic page context still follows the autoContext switch) |
| `LeadChat.getContext()` | Read the current host context |
| `LeadChat.getPageContext()` | Read the widget-collected page context (read-only, useful for debugging) |
| `LeadChat.open(options?)` | Open the chat window; pass `{ mode: "fullscreen" }` or `{ fullscreen: true }` to open fullscreen |
| `LeadChat.close()` | Close the chat window |
| `LeadChat.setMode(mode)` | Set window mode: `"window"` or `"fullscreen"` |
| `LeadChat.toggleFullscreen()` | Toggle between windowed and fullscreen |
| `LeadChat.on(event, cb)` / `LeadChat.off(event, cb)` | Subscribe / unsubscribe to client-side events (v0.6.4; pre-load queue `["on", event, cb]` supported; `"*"` listens to all) |

`init` options: `assistant` (ID string or `{ id }`), `context`, `autoContext` (default `true`; `false` disables automatic page URL/title/referrer capture, also available as `data-auto-context="false"`), `api`, `theme`, `position`, `title`, `welcome`, `icon`, `questions` (array of suggested-question strings, overriding the admin settings), `mode` (`"window"` / `"fullscreen"`; `fullscreen: true` also accepted).

Client-side events (v0.6.4): `conversation.created` (first conversation ID received), `message.sent` (visitor message sent), `reply.received` (a reply finished; callback gets the full response payload), `data.collected` (structured data captured), `window.open` / `window.close`. For business-system integration — especially server-only events like conversation close — configure the per-assistant **Webhook** in the admin panel; see [docs/API.md](docs/API.md).

**Window modes and dragging (v0.6.2)**

- **Windowed / fullscreen**: a fullscreen button in the chat header expands the panel to fill the browser; the visitor's choice is remembered locally. Hosts can set the initial mode via `data-mode="fullscreen"` or `init({ mode: "fullscreen" })`. On screens ≤480px the windowed panel is already fullscreen. Press `Esc` to close.
- **Draggable**: both the floating button and the panel header can be dragged (mouse and touch); the panel and bubble follow and are clamped to the viewport. The position is remembered locally; fullscreen mode is not draggable.

**Suggested questions (v0.6.3)**

Configure them under Assistants → edit an assistant → Reception settings, one per line, up to 6 (60 characters each; blanks and duplicates are dropped). Leave it empty to hide them. When a visitor opens the window they appear as pill buttons above the input, and clicking one sends it as the question. They show up only in a **fresh conversation** — never during history replay — and collapse after the first message. Hosts can override them per page with `init({ questions: [...] })` (page-side wins over admin settings).

**Legacy data-* attributes (still supported)**

The widget derives the backend root URL from its own script URL, so same-origin deployments — including reverse-proxied subpaths such as `/leadchat/` — need no `data-api`. The `data-assistant` attribute selects an assistant:

| Attribute | Description | Default |
|---|---|---|
| `data-api` | Backend URL; omit for same-origin (including subpath) deployments | Auto-derived |
| `data-assistant` | Assistant ID | `default` |
| `data-theme` | Theme color (forced; takes precedence over admin settings) | Admin setting |
| `data-position` | Button position: `right` / `left` | Admin setting |
| `data-icon` | Button icon: `chat` / `message` / `headset` / `spark` / `smile` | Admin setting |
| `data-title` | Window title | Company name |
| `data-welcome` | Welcome message | Admin setting |
| `data-mode` | Window mode: `window` / `fullscreen` | `window` |

> The `?v=x.y.z` query string is for cache busting: after a server upgrade, customer sites automatically fetch the new widget.

### Local development (without Docker)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload --port 11999
```

It starts without a `.env` file (default password `admin123`). Outside Docker, the first knowledge-base upload downloads the built-in embedding model (~80MB; you can also place it under `~/.cache/chroma/onnx_models/` in advance); the Docker image ships it preloaded.

## Supported LLM providers

Add models in the admin panel ("Models"), grouped into **Public models** and **Private models**; multiple models can be switched between at any time:

| Group | Service | Example models | Notes |
|------|---------|---------|------|
| Public | DeepSeek | `deepseek-chat` / `deepseek-v4-pro` | Good price/performance |
| Public | OpenAI | `gpt-5.4-mini` / `gpt-5.4-nano` | |
| Public | Qwen | `qwen-plus` / `qwen3.8-max` | Alibaba Cloud Bailian; `qwen-plus` always points to the latest version |
| Public | Zhipu GLM | `glm-4.7-flash` / `glm-5.3` | `glm-4.7-flash` is free |
| Private | Ollama | `qwen3.5` / `gpt-oss:20b` | Fully local; inside containers use base `http://host.docker.internal:11434` |
| Private | OpenAI-compatible service | Any compatible model | vLLM / self-hosted gateways; API base required |

Embeddings use the built-in local model (all-MiniLM-L6-v2), shipped with the image: offline-ready, zero API cost, data stays on your server, and no configuration is needed.

## Admin panel

- **Dashboard** — today's / total conversations, collected data, messages and document stats
- **Models** — pick from grouped public/private model services, manage multiple chat models, connectivity test, instant switching
- **Assistants** — create from scenario templates, edit Instructions, collection mode (ask/collect) and data type, arrange business fields, context whitelist and UI overrides; generate both embed snippets with one click
- **Conversations** — full chat history, knowledge sources cited by the AI, detail drawer; close / delete supported
- **Knowledge base** — drag-and-drop upload with two-stage progress (transfer percentage → parsing & vectorizing), automatic chunking and vectorization
- **Collected data** — structured records captured by each assistant (tickets / requirements / appointments / custom / leads), filterable by type and assistant, with status workflow
- **System settings** — global defaults: company info, system prompt, and the default widget skin (theme color / icon / position). Per-assistant welcome message, auto-popup (off by default) and collection rules live in the assistant editor

## Configuration

See [docs/CONFIG.md](docs/CONFIG.md) for the full reference. Chat models are configured under "Models" in the admin panel; model keys are no longer read from environment variables.

| Variable | Default | Description |
|---|---|---|
| `ADMIN_PASSWORD` | `admin123` | Admin password; override for production deployments |
| `DATABASE_URL` | SQLite | Switch to PostgreSQL: `postgresql+asyncpg://user:pass@host:5432/leadchat` |
| `CORS_ORIGINS` | `*` | Allowed CORS origins |
| `CONVERSATION_TIMEOUT_MINUTES` | `30` | Idle auto-close threshold; `0` disables it |
| `BRANDING_FOOTER_ENABLED` | `true` | Branding footer; set `false` to hide |

## Building & development

```
LeadChat/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI entry (static mounts, cache policy)
│   │   ├── config.py        # Environment settings
│   │   ├── database.py      # async DB
│   │   ├── models/          # assistant / conversation / message / knowledge / config
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── routers/         # auth / chat / assistants / collected_data / knowledge / config
│   │   └── services/        # assistant_store / business_fields / context / chat_engine
│   │                        # data_collector / llm / rag / document / config_store
│   └── requirements.txt
├── widget/
│   ├── src/                 # api / md / ui / chat / embed / styles
│   ├── build.js             # Build script (no npm dependencies)
│   └── dist/leadchat.min.js # Built single-file widget
├── admin/index.html         # Admin panel (Vue3 + antd, single file)
├── docs/                    # Deployment / configuration / API docs
├── Dockerfile / docker-compose.yml
├── VERSION                  # Single source of truth for the version number
└── .env.example
```

### Backend development

```bash
cd backend && uvicorn app.main:app --reload --port 11999
# Interactive API docs: http://127.0.0.1:11999/docs
```

### Widget development & build

After editing `widget/src/`, rebuild the single file (no npm install needed):

```bash
cd widget
node build.js        # outputs dist/leadchat.min.js
node --check dist/leadchat.min.js
```

> After changing the widget, bump the `?v=x.y.z` parameter on the demo page and in the admin embed snippet, so visitors don't get a cached old version.

### Admin panel development

`admin/index.html` is a single-file application (Vue 3 + Ant Design Vue loaded from the local vendor directory). With Docker, rebuild the image after changes:

```bash
docker compose up -d --build
```

Data and the model cache live in the `./data` bind mount and the `chroma_cache` volume respectively, so rebuilds don't affect them.

### Common operations

```bash
docker compose logs -f          # follow logs
docker compose restart          # restart
docker compose down             # stop (data retained)
docker compose down -v          # stop and remove the model-cache volume (./data is still retained)
```

## FAQ

**Q: Can I use it without an API key?**
Yes. The service starts normally and the AI returns a fallback message; once you fill in a key, the real model is used immediately.

**Q: Knowledge-base upload appears "stuck"?**
The first upload prepares the local embedding model (~80MB); with Docker it is persisted in the `chroma_cache` volume, so container rebuilds don't re-download it. Two-stage progress is shown during upload.

**Q: Can it run on an intranet / air-gapped environment?**
Yes. All admin-panel front-end dependencies are vendored locally; the Ollama + local embedding combination runs fully offline.

**Q: I changed the theme color/icon in the admin panel but the widget didn't change?**
Make sure the embed tag doesn't force `data-theme`/`data-icon` (script attributes take precedence over admin settings); a normal refresh picks up the new configuration.

## Roadmap

A note on version numbers: LeadChat started as an internal tool inside our own business systems and went through several internal iterations before we decided to open-source it. That is why the first public release starts at 0.5.x rather than 0.0.1; the entries below v0.5 are the internal iteration record.

LeadChat focuses on the Web AI Interaction Layer. It is not meant to become an AI platform or an agent platform; the goal is to let AI enter existing web applications at low cost and with reasonable safety, interacting with users, knowledge and business systems.

### Released

- [x] v0.1 Basic chat + Web Widget + Docker
- [x] v0.2 RAG knowledge base + admin panel
- [x] v0.3 Trial run on our own website; iterated and fixed the problems that came up
- [x] v0.4 Configurable assistants, Business Fields, Collected Data, Web Context, Embed API
- [x] v0.5.x Assistant-first refactor, SSE streaming, Markdown rendering and other pre-release polish
- [x] v0.6.0 Multi-model switching, provider-based model management, built-in local embeddings
- [x] v0.6.1 Improving LeadChat usability: zero-config startup, public/private provider grouping with real brand icons, simpler admin configuration
- [x] v0.6.2 Widget interaction: windowed/fullscreen modes, draggable button and panel header (remembered position, viewport clamping), Esc to close, Embed API mode control
- [x] v0.6.3 Suggested questions: per-assistant common questions, one click to ask; widget mobile adaptation (vw/vh, safe areas, soft keyboard)
- [x] v0.6.4 Conversation events & Webhooks: per-assistant lifecycle event delivery with retries and delivery records; Embed API client-side event subscription; per-assistant model and knowledge-scope configuration

### v0.6 — Interaction Experience

- [x] In-dashboard multi-model switching
- [x] Suggested Questions (v0.6.3)
- [x] Widget mobile adaptation (v0.6.3)
- [x] Conversation events + Webhook (v0.6.4: created / first message / data captured / closed; per-assistant config, retries, delivery records)
- [x] Embed API enhancements (v0.6.4: client-side events on/off)
- [x] Per-assistant model and knowledge-base configuration (v0.6.4: assistants can pin a chat model; documents are assigned to assistants and retrieval is filtered by scope)
- [x] Widget interaction improvements (v0.6.2: windowed/fullscreen modes, draggable)

### v0.7 — Retrieval & Context

- [x] BM25 + vector hybrid search
- [x] Reranking (v0.7.3: optional HTTP rerank API for SiliconFlow / Cohere / Jina, automatic RRF fallback)
- [x] Metadata-filtered retrieval (v0.7.4: file type / filename substring / assistant ownership / shared-only / upload date range)
- [x] Per-assistant knowledge bases (v0.6.4: single collection + metadata filtering, "shared + own" / "own only")
- [x] Web Context enhancements (v0.7.5: automatic page URL/title/referrer, host overrides, updateContext/clearContext/getPageContext, friendly labels)
- [x] Context lifecycle and security policies (v0.7.6: sensitive-key blocking, key/value cleaning, URL token redaction, 4000-char budget, untrusted-data framing, cleanup on conversation close)
- [x] Retrieval trace and citation improvements (v0.7.7: numbered sources aligned with prompt citations, expandable snippets and relevance in the widget, admin citation display, retrieval trace)
- [x] Source visibility switch (v0.7.8: per-assistant control over whether visitors see sources; when off the prompt stops requesting citation markers while admin records keep them)

### v0.8 — Actions & MCP

- [ ] Action / Tool abstraction
- [ ] HTTP / Webhook Action
- [ ] MCP Client — call MCP tools
- [ ] Tool schemas and parameter validation
- [ ] Tool-call confirmation and security policies
- [ ] Assistants triggering business-system actions directly

> LeadChat only consumes MCP / tools. It will not run an MCP server platform or a tool marketplace.

### v0.9 — Production Readiness

- [ ] Rate limiting
- [ ] Webhook signatures
- [ ] Prompt injection hardening
- [ ] Tool / context access control
- [ ] Conversation trace
- [ ] LLM / retrieval / tool observability
- [ ] Health checks / metrics
- [ ] Backup / migration / recovery
- [ ] Production deployment documentation

### v1.0 — Web AI Assistant Foundation

v1.0 will include no billing or commercial edition. The goal is a complete, stable open-source Web AI interaction layer covering assistants, conversations, knowledge, hybrid retrieval, web context, business data, actions, MCP, webhooks, observability and security.

### v1.x — Ongoing evolution

- [ ] More LLM / embedding providers
- [ ] More knowledge connectors
- [ ] More Action / Tool adapters
- [ ] Workspace resource isolation
- [ ] Community-contributed assistant templates
- [ ] More web framework / CMS integrations

### Product boundary

LeadChat does not plan to become:

- An agent runtime / multi-agent orchestration platform
- An MCP server platform
- An A2A platform
- A SaaS billing / payment platform

These are left to other projects or a future AI platform. LeadChat's boundary is:

> Connect AI with users and business systems through the Web.

## Contributing

Issues and pull requests are welcome: fork → branch → commit → PR. For back-end changes, please make sure uvicorn starts cleanly and the core endpoints work.

- Found a bug? [Bug Report](https://github.com/XingTuLink/LeadChat/issues/new?template=bug_report.yml)
- Have an idea? [Feature Request](https://github.com/XingTuLink/LeadChat/issues/new?template=feature_request.yml)

## License

Licensed under the [GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE), © Xi'an Zhanshang Yueming Software Technology Co., Ltd.

Key obligation: if you modify the software and make it available to users over a network (including SaaS / hosted offerings), you must make your complete modified source code available to those users under the same license. A commercial license without the AGPL obligations is available from the copyright holder on request.
