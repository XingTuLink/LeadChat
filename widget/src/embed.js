/**
 * LeadChat Widget - 入口
 *
 * 两种嵌入配置方式（可混用，程序化 init 优先级高于 script data-* 属性）：
 *
 * 1) 旧版自动引导（继续支持）：
 *    <script src=".../leadchat.min.js" data-api="https://host" data-assistant="support"></script>
 *
 * 2) v0.5 Embed API（脚本加载前用队列，加载后直接调用）：
 *    window.LeadChat = window.LeadChat || [];
 *    LeadChat.init({
 *      api: "https://host",            // 可省略，默认按脚本地址推导
 *      assistant: "support",           // 助手 ID（或 { id: "support" }），省略=默认助手（纯问答）
 *      context: { page: "detail", order_id: "O-123" }, // 宿主业务上下文（扁平键值）
 *      autoContext: true,              // 自动附带 page_url / page_title / page_referrer（默认开启）
 *      theme: "dark", position: "right", title: "售后助手",
 *      welcome: "你好", icon: "https://.../icon.png",
 *      questions: ["怎么收费？", "支持私有化部署吗？"],   // 快捷问题，覆盖后台按助手配置（最多 6 条）
 *      mode: "fullscreen"                 // 窗口模式："window" 小窗（默认）/ "fullscreen" 全屏
 *    });
 *    // 运行时：LeadChat.setContext({...})、LeadChat.updateContext({...})、LeadChat.clearContext()
 *    // LeadChat.open()、LeadChat.close()
 *    // LeadChat.setMode("fullscreen")、LeadChat.toggleFullscreen()
 *
 * 3) v0.6.4 客户端事件（脚本加载前同样可排队 ["on", name, cb]）：
 *    LeadChat.on("conversation.created", function (e) { ... });  // 首次拿到对话 ID
 *    LeadChat.on("message.sent",        function (e) { ... });  // 访客消息发出，e.message
 *    LeadChat.on("reply.received",      function (e) { ... });  // 一轮回复完成（完整响应）
 *    LeadChat.on("data.collected",      function (e) { ... });  // 结构化数据收齐，e.dataType
 *    LeadChat.on("window.open",  function (e) {});
 *    LeadChat.on("window.close", function (e) {});
 *    // "*" 可订阅全部事件（回调第二参数为事件名）；LeadChat.off(name, cb) 取消
 *    // 注意：服务端 Webhook 事件（含 conversation.closed）比客户端事件更完整，
 *    //       访客端无法感知超时自动关闭等事件，业务集成请以服务端 Webhook 为准。
 */
(function boot() {
  var script = document.currentScript;
  var ownSrc = script && script.src;
  // async/defer 或动态插入执行时 document.currentScript 可能为 null，
  // 此时不能简单取"最后一个 script"（可能是无 src 的内联脚本），需按文件名特征反查自身
  if (!ownSrc) {
    var scripts = document.getElementsByTagName("script");
    for (var i = scripts.length - 1; i >= 0; i--) {
      var s = scripts[i];
      if (s.src && /leadchat(?:\.min)?\.js(?:[?#]|$)/i.test(s.src)) {
        script = s;
        ownSrc = s.src;
        break;
      }
    }
  }
  // data-api 可省略：默认从挂件脚本自身地址推导后端根地址
  //   https://chat.example.com/widget/leadchat.min.js      → https://chat.example.com
  //   https://www.example.com/leadchat/widget/leadchat.min.js → https://www.example.com/leadchat
  // 仅当后端地址与挂件脚本地址不在一起时，才需显式指定 data-api
  var scriptBase = "";
  if (ownSrc) {
    try {
      var u = new URL(ownSrc, location.href);
      scriptBase = u.origin + u.pathname.replace(/\/widget\/[^/]*$/, "").replace(/\/+$/, "");
    } catch (e) { scriptBase = ""; }
  }
  if (!scriptBase) scriptBase = location.origin;
  function dataAttr(name) {
    try { return (script && script.getAttribute && script.getAttribute(name)) || ""; }
    catch (e) { return ""; }
  }
  var api = dataAttr("data-api") || scriptBase;

  var opts = {
    api: api.replace(/\/+$/, ""),
    assistant: dataAttr("data-assistant"),
    theme: dataAttr("data-theme"),
    position: dataAttr("data-position"),
    welcome: dataAttr("data-welcome"),
    title: dataAttr("data-title"),
    icon: dataAttr("data-icon"),
    questions: null,
    mode: dataAttr("data-mode") === "fullscreen" ? "fullscreen"
        : dataAttr("data-mode") === "window" ? "window" : "",
    autoContext: dataAttr("data-auto-context") !== "false",
    context: null
  };

  // ---- 收集脚本加载前通过 LeadChat.init(...) 排队的配置 ----
  var prev = window.LeadChat;
  var queued = [];
  var queuedListeners = [];
  if (Array.isArray(prev)) {
    for (var j = 0; j < prev.length; j++) {
      var item = prev[j];
      if (Array.isArray(item) && item[0] === "init" && item[1]) queued.push(item[1]);
      // ["on", 事件名, 回调]：脚本加载前排队的事件订阅
      else if (Array.isArray(item) && item[0] === "on" && typeof item[2] === "function")
        queuedListeners.push([item[1], item[2]]);
      else if (item && typeof item === "object" && !Array.isArray(item)) queued.push(item);
    }
  } else if (prev && typeof prev === "object" && !prev.__lcReady) {
    // window.LeadChat = { assistant: "x", context: {...} } 形式的预配置
    queued.push(prev);
  }

  // ---- 客户端事件中心（v0.6.4）----
  var listeners = {};
  function onEvent(name, cb) {
    if (!name || typeof cb !== "function") return;
    (listeners[name] = listeners[name] || []).push(cb);
  }
  function offEvent(name, cb) {
    if (!listeners[name]) return;
    listeners[name] = listeners[name].filter(function (fn) { return fn !== cb; });
  }
  function emitEvent(name, data) {
    var fire = function (fn) {
      try { fn(data || {}, name); } catch (e) { /* 接入方回调异常不得影响挂件 */ }
    };
    (listeners[name] || []).slice().forEach(fire);
    (listeners["*"] || []).slice().forEach(fire);
  }
  queuedListeners.forEach(function (pair) { onEvent(pair[0], pair[1]); });
  window.__lc_emit = emitEvent;

  function pickAssistant(v) {
    if (!v) return "";
    if (typeof v === "string") return v;
    if (typeof v === "object") return v.id || v.assistantId || "";
    return "";
  }

  function applyInit(o, live) {
    if (!o || typeof o !== "object") return;
    if (o.api) opts.api = String(o.api).replace(/\/+$/, "");
    var aid = pickAssistant(o.assistant || o.assistantId);
    if (aid) opts.assistant = aid;
    if (o.context && typeof o.context === "object") opts.context = o.context;
    if (typeof o.autoContext === "boolean") opts.autoContext = o.autoContext;
    // 快捷问题：页面端传入即覆盖后台配置（仅数组，长度与条数由挂件侧裁剪）
    if (Object.prototype.toString.call(o.questions) === "[object Array]") opts.questions = o.questions;
    if (o.mode === "fullscreen" || o.mode === "window") opts.mode = o.mode;
    else if (o.fullscreen === true) opts.mode = "fullscreen";
    else if (o.fullscreen === false) opts.mode = "window";
    ["theme", "position", "welcome", "title", "icon"].forEach(function (k) {
      if (o[k]) opts[k] = o[k];
    });
    if (live) {
      // 挂件启动后仅 assistant/context/autoContext/窗口模式可热更新（外观与 API 地址启动时已定）
      LC_STATE.assistantId = opts.assistant || null;
      LC_STATE.autoContext = opts.autoContext !== false;
      LC_STATE.context = opts.context || null;
      if (window.__lc_ui && opts.mode) window.__lc_ui.setMode(opts.mode);
    } else {
      window.__lc_opts = opts;
    }
  }

  queued.forEach(function (o) { applyInit(o, false); });
  window.__lc_opts = opts;

  // ---- 对外 Embed API ----
  function setHostContext(ctx) {
    opts.context = ctx && typeof ctx === "object" ? ctx : null;
    LC_STATE.context = opts.context;
  }
  window.LeadChat = {
    __lcReady: true,
    version: "0.6.4",
    init: function (o) { applyInit(o, true); },
    setContext: setHostContext,
    // v0.7.5：合并式更新（适合 SPA 局部变化），null/undefined 表示移除该键
    updateContext: function (patch) {
      if (!patch || typeof patch !== "object") return;
      var next = {};
      var base = opts.context;
      if (base) {
        for (var key in base) {
          if (Object.prototype.hasOwnProperty.call(base, key)) next[key] = base[key];
        }
      }
      for (var k in patch) {
        if (!Object.prototype.hasOwnProperty.call(patch, k)) continue;
        if (patch[k] === null || patch[k] === undefined) delete next[k];
        else next[k] = patch[k];
      }
      setHostContext(next);
    },
    clearContext: function () { setHostContext(null); },
    getContext: function () { return LC_STATE.context; },
    // 挂件自动采集的页面上下文（只读），便于接入方排查
    getPageContext: function () { return lcCollectPageContext(); },
    // o 可空；传 { fullscreen: true } 或 { mode: "fullscreen" } 直接以全屏打开
    open: function (o) {
      if (!window.__lc_ui) return;
      if (o) {
        if (o.mode === "fullscreen" || o.mode === "window") __lc_ui.setMode(o.mode);
        else if (o.fullscreen === true) __lc_ui.setMode("fullscreen");
      }
      __lc_ui.openWindow();
    },
    close: function () { if (window.__lc_ui) __lc_ui.closeWindow(); },
    setMode: function (mode) { if (window.__lc_ui) __lc_ui.setMode(mode); },
    toggleFullscreen: function () { if (window.__lc_ui) __lc_ui.toggleFullscreen(); },
    // 客户端事件订阅：见文件头部事件清单；"*" 订阅全部
    on: onEvent,
    off: offEvent
  };

  function start() {
    fetchWidgetConfig(opts.api, opts.assistant).then(function (remote) {
      remote = remote || {};
      if (remote.assistant_id) {
        opts.assistant = remote.assistant_id;
        LC_STATE.assistantId = remote.assistant_id;
      }
      initWidget(opts, remote);
      initChat();
    }).catch(function () {
      initWidget(opts, {});
      initChat();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
