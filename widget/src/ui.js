/**
 * LeadChat Widget - UI 渲染（Shadow DOM 隔离）
 */
function lcEscapeHtml(str) {
  return String(str == null ? "" : str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

var LC_SVG_CHAT = '<svg viewBox="0 0 24 24"><path d="M12 3C6.5 3 2 6.9 2 11.7c0 2.8 1.6 5.3 4 6.9V22l3.7-2c.7.1 1.5.2 2.3.2 5.5 0 10-3.9 10-8.7S17.5 3 12 3zm0 14.4c-.7 0-1.5-.1-2.1-.2l-2.9 1.6v-2.9C4.6 14.8 3.6 13.3 3.6 11.7 3.6 7.8 7.4 4.6 12 4.6s8.4 3.2 8.4 7.1-3.8 5.7-8.4 5.7z"/></svg>';
var LC_SVG_SEND = '<svg viewBox="0 0 24 24"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>';
var LC_SVG_EXPAND = '<svg viewBox="0 0 24 24"><path d="M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z"/></svg>';
var LC_SVG_COMPRESS = '<svg viewBox="0 0 24 24"><path d="M5 16h3v3h2v-5H5v2zm3-8H5v2h5V5H8v3zm6 11h2v-3h3v-2h-5v5zm2-11V5h-2v5h5V8h-3z"/></svg>';

// 浮动按钮预设图标（key 与管理后台"按钮图标"选择器一致）
var LC_ICONS = {
  chat: LC_SVG_CHAT,
  message: '<svg viewBox="0 0 24 24"><path d="M20 2H4a2 2 0 0 0-2 2v18l4-4h14a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zM7 9h10v2H7V9zm6 5H7v-2h6v2z"/></svg>',
  headset: '<svg viewBox="0 0 24 24"><path d="M12 1a9 9 0 0 0-9 9v7a3 3 0 0 0 3 3h3v-8H5v-2a7 7 0 0 1 14 0v2h-4v8h3a3 3 0 0 0 3-3v-7a9 9 0 0 0-9-9z"/></svg>',
  spark: '<svg viewBox="0 0 24 24"><path d="M12 2l2.4 7.2L22 12l-7.6 2.8L12 22l-2.4-7.2L2 12l7.6-2.8z"/></svg>',
  smile: '<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zM8.5 9a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zm7 0a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zm-8.3 4.6a1 1 0 0 1 1.4.2 4.2 4.2 0 0 0 6.8 0 1 1 0 1 1 1.6 1.2 6.2 6.2 0 0 1-10 0 1 1 0 0 1 .2-1.4z"/></svg>'
};

// 快捷问题规范化：接受数组或换行分隔字符串，去空去重，最多 6 条、每条 60 字
function lcNormalizeQuestions(value) {
  var items;
  if (typeof value === "string") items = value.split(/[\r\n]+/);
  else if (Object.prototype.toString.call(value) === "[object Array]") items = value;
  else return [];
  var out = [];
  for (var i = 0; i < items.length; i++) {
    var text = String(items[i] == null ? "" : items[i]).trim().slice(0, 60);
    if (!text || out.indexOf(text) !== -1) continue;
    out.push(text);
    if (out.length >= 6) break;
  }
  return out;
}

// 图标值 → HTML：预设 key 直接映射；http/data:/ 以 / 开头视为图片地址
function lcFabIconHtml(icon) {
  var v = String(icon == null ? "" : icon).trim();
  if (v && (v.indexOf("http") === 0 || v.indexOf("data:") === 0 || v.charAt(0) === "/")) {
    return '<img src="' + lcEscapeHtml(v) + '" alt=""/>';
  }
  return LC_ICONS[v] || LC_ICONS.chat;
}

// 由主题色算法计算悬浮色：HSL 色相/饱和度保持不变，仅调亮度——
// 偏亮（L>42%）则加深 12%，偏暗则提亮 14%，保证悬浮态同色系且对比可感知
function lcComputeHoverColor(hex) {
  var m = /^#?([0-9a-f]{6})$/i.exec(String(hex || "").trim());
  if (!m) return "";
  var n = parseInt(m[1], 16);
  var r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  var max = Math.max(r, g, b), min = Math.min(r, g, b);
  var h = 0, s = 0, l = (max + min) / 2;
  if (max !== min) {
    var d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6;
    else if (max === g) h = ((b - r) / d + 2) / 6;
    else h = ((r - g) / d + 4) / 6;
  }
  l = l > 0.42 ? l - 0.12 : Math.min(1, l + 0.14);
  function hue2rgb(p, q, t) {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  }
  var r2, g2, b2;
  if (s === 0) { r2 = g2 = b2 = l; }
  else {
    var q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    var p = 2 * l - q;
    r2 = hue2rgb(p, q, h + 1 / 3);
    g2 = hue2rgb(p, q, h);
    b2 = hue2rgb(p, q, h - 1 / 3);
  }
  function toHex(v) {
    var x = Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16);
    return x.length === 1 ? "0" + x : x;
  }
  return "#" + toHex(r2) + toHex(g2) + toHex(b2);
}

function initWidget(opts, remote) {
  LC_API = opts.api;
  var theme = opts.theme || (remote && remote.widget_theme) || "#4F46E5";
  var position = opts.position || (remote && remote.widget_position) || "right";
  var title = opts.title || (remote && remote.company_name) || "AI 助手";
  var welcome = opts.welcome || (remote && remote.welcome_message)
    || "你好，我是这个系统的 AI 助手，可以帮你查询信息、回答问题或协助完成相关操作。";
  var popupMessage = (remote && remote.popup_message) || welcome;
  var popupDelay = parseFloat(remote && remote.auto_popup_delay);
  if (isNaN(popupDelay) || popupDelay < 0) popupDelay = 0;
  var icon = opts.icon || (remote && remote.widget_icon) || "chat";
  var footerEnabled = !(remote && remote.footer_enabled === false);
  // 参考来源可见性：助手配置关闭时不渲染来源（后端同时不会下发 sources）
  var showSources = !(remote && remote.show_sources === false);
  // 快捷问题：页面端 init/data 覆盖优先，其次助手配置，未配置则不展示
  var questions = lcNormalizeQuestions(
    opts.questions && opts.questions.length ? opts.questions : (remote && remote.suggested_questions)
  );
  var suggestDismissed = false;
  // 结构化业务字段由后端在对话中自动采集，挂件不渲染任何表单

  // 宿主元素 + Shadow DOM
  var host = document.createElement("div");
  host.id = "leadchat-root";
  var shadow = host.attachShadow({ mode: "open" });
  var style = document.createElement("style");
  style.textContent = LC_CSS;
  shadow.appendChild(style);

  var root = document.createElement("div");
  root.className = "lc-root lc-root--" + (position === "left" ? "left" : "right");
  root.style.setProperty("--lc-primary", theme);
  var hoverColor = lcComputeHoverColor(theme);
  if (hoverColor) root.style.setProperty("--lc-primary-dark", hoverColor);
  root.innerHTML =
    '<button class="lc-fab" aria-label="打开聊天">' + lcFabIconHtml(icon) + "</button>" +
    '<div class="lc-bubble" style="display:none">' +
    '  <button class="lc-bubble-close" aria-label="关闭">×</button>' +
    '  <div class="lc-bubble-text">' + lcEscapeHtml(popupMessage) + "</div>" +
    "</div>" +
    '<div class="lc-window lc-window--hidden">' +
    '  <div class="lc-header">' +
    '    <div><div class="lc-header-title">' + lcEscapeHtml(title) + "</div>" +
    '    <div class="lc-header-status"><span class="lc-dot"></span>在线</div></div>' +
    '    <div class="lc-header-actions">' +
    '      <button class="lc-header-full" aria-label="全屏显示" title="全屏显示">' + LC_SVG_EXPAND + "</button>" +
    '      <button class="lc-header-close" aria-label="关闭聊天">×</button>' +
    '    </div>' +
    "  </div>" +
    '  <div class="lc-messages"></div>' +
    (questions.length
      ? '  <div class="lc-suggest" style="display:none">' +
        '    <div class="lc-suggest-title">你可以这样问</div>' +
        '    <div class="lc-suggest-list"></div>' +
        "  </div>"
      : "") +
    '  <div class="lc-footer">' +
    '    <input class="lc-input" type="text" placeholder="输入您的问题..."/>' +
    '    <button class="lc-send" aria-label="发送">' + LC_SVG_SEND + "</button>" +
    "  </div>" +
    (footerEnabled
      ? '<a class="lc-brand" href="https://www.zsoftym.com" target="_blank" rel="noopener noreferrer">' +
        "Powered by 栈上月明 (zsoftym.com) <span class=\"lc-brand-sep\">|</span> " +
        '<span class="lc-brand-icp">陕ICP备2026016303号-1</span></a>'
      : "") +
    "</div>";
  shadow.appendChild(root);
  document.body.appendChild(host);

  // 元素引用
  var ui = {
    root: root,
    fab: root.querySelector(".lc-fab"),
    bubble: root.querySelector(".lc-bubble"),
    window: root.querySelector(".lc-window"),
    header: root.querySelector(".lc-header"),
    fullBtn: root.querySelector(".lc-header-full"),
    headerClose: root.querySelector(".lc-header-close"),
    messages: root.querySelector(".lc-messages"),
    input: root.querySelector(".lc-input"),
    sendBtn: root.querySelector(".lc-send"),
    bubbleClose: root.querySelector(".lc-bubble-close"),
    bubbleText: root.querySelector(".lc-bubble-text"),
    suggest: root.querySelector(".lc-suggest"),
    suggestList: root.querySelector(".lc-suggest-list")
  };

  // 快捷问题按钮：点击即等同访客输入该问题并发送
  if (ui.suggestList) {
    questions.forEach(function (text) {
      var item = document.createElement("button");
      item.type = "button";
      item.className = "lc-suggest-item";
      item.textContent = text;
      item.addEventListener("click", function () {
        hideSuggestions();
        ui.input.value = text;
        ui.sendBtn.click();
      });
      ui.suggestList.appendChild(item);
    });
  }

  // ---------- 行为 ----------
  function scrollBottom() {
    ui.messages.scrollTop = ui.messages.scrollHeight;
  }

  function sourceLabel(source, index) {
    var no = source.citation || index + 1;
    var name = source.filename || "知识库";
    var score = typeof source.score === "number" && isFinite(source.score)
      ? Math.round(source.score * 100) + "%" : "";
    return "[" + no + "] " + name + (score ? " · " + score : "");
  }

  function renderSources(wrap, sources) {
    if (!showSources || !sources || !sources.length) return;
    var box = document.createElement("div");
    box.className = "lc-msg-sources";
    var title = document.createElement("div");
    title.className = "lc-src-title";
    title.textContent = "参考来源（点击查看片段）";
    box.appendChild(title);

    var list = document.createElement("div");
    list.className = "lc-src-list";
    var detail = document.createElement("div");
    detail.className = "lc-src-detail";
    detail.hidden = true;

    // 最多展示 8 条，避免小窗被引用列表挤满；编号与 Prompt 中的 [n] 对齐
    sources.slice(0, 8).forEach(function (source, index) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "lc-src-chip";
      chip.textContent = sourceLabel(source, index);
      chip.title = (source.content || "").slice(0, 300);
      var key = String(source.doc_id || "") + ":" +
        String(source.chunk_index === undefined || source.chunk_index === null ? index : source.chunk_index);
      chip.addEventListener("click", function () {
        if (!detail.hidden && detail.getAttribute("data-key") === key) {
          detail.hidden = true;
          return;
        }
        var text = source.content || "（无片段内容）";
        if (typeof source.score === "number" && isFinite(source.score)) {
          text += "\n\n相关度：" + Math.round(source.score * 100) + "%";
        }
        detail.textContent = text;
        detail.setAttribute("data-key", key);
        detail.hidden = false;
        scrollBottom();
      });
      list.appendChild(chip);
    });
    box.appendChild(list);
    box.appendChild(detail);
    wrap.appendChild(box);
  }

  function appendMessage(isUser, content, sources) {
    var wrap = document.createElement("div");
    wrap.className = "lc-msg " + (isUser ? "lc-msg--user" : "lc-msg--ai");
    var inner = document.createElement("div");
    inner.className = "lc-msg-inner";
    if (isUser) {
      // 用户消息按纯文本渲染；AI 消息走安全 Markdown 渲染器
      inner.textContent = content;
    } else {
      inner.classList.add("lc-md");
      inner.innerHTML = lcRenderMarkdown(content);
    }
    wrap.appendChild(inner);
    if (!isUser) renderSources(wrap, sources);
    ui.messages.appendChild(wrap);
    scrollBottom();
  }

  // 流式 AI 气泡：先创建空气泡，随 token 到达反复渲染增量 Markdown，结束时 setSources
  function appendAIRow() {
    var wrap = document.createElement("div");
    wrap.className = "lc-msg lc-msg--ai";
    var inner = document.createElement("div");
    inner.className = "lc-msg-inner lc-md";
    wrap.appendChild(inner);
    ui.messages.appendChild(wrap);
    return {
      el: wrap,
      setText: function (text) {
        inner.innerHTML = lcRenderMarkdown(text);
        scrollBottom();
      },
      setSources: function (sources) {
        renderSources(wrap, sources);
        scrollBottom();
      }
    };
  }

  function showTyping() {
    var el = document.createElement("div");
    el.className = "lc-msg lc-msg--ai lc-typing-row";
    el.innerHTML =
      '<div class="lc-msg-inner"><div class="lc-typing"><span></span><span></span><span></span></div></div>';
    ui.messages.appendChild(el);
    scrollBottom();
    return el;
  }

  function hideTyping(el) {
    if (el && el.parentNode) el.parentNode.removeChild(el);
  }

  function showBubble() {
    try {
      if (sessionStorage.getItem("lc_bubble_closed")) return;
    } catch (e) { /* 忽略隐私模式错误 */ }
    ui.bubble.style.display = "block";
  }
  function hideBubble(keep) {
    ui.bubble.style.display = "none";
    if (!keep) {
      try { sessionStorage.setItem("lc_bubble_closed", "1"); } catch (e) { /* 忽略 */ }
    }
  }

  // 快捷问题：由 chat.js 在「确认是全新对话」时调用展示，避免历史会话重复出现
  function showSuggestions() {
    if (!ui.suggest || suggestDismissed) return;
    ui.suggest.style.display = "flex";
  }
  function hideSuggestions() {
    suggestDismissed = true;
    if (ui.suggest) ui.suggest.style.display = "none";
  }

  function openWindow() {
    root.classList.add("lc-root--open");
    ui.window.classList.remove("lc-window--hidden");
    hideBubble();
    // 仅精确指针（鼠标）自动聚焦；触屏端聚焦会强制弹出软键盘，访客可能只想先看欢迎语
    var finePointer = !window.matchMedia || window.matchMedia("(pointer: fine)").matches;
    if (finePointer) ui.input.focus();
    if (typeof window.__lc_emit === "function") window.__lc_emit("window.open", {});
    if (typeof onWindowOpened === "function") onWindowOpened();
  }
  function closeWindow() {
    ui.window.classList.add("lc-window--hidden");
    root.classList.remove("lc-root--open");
    if (typeof window.__lc_emit === "function") window.__lc_emit("window.close", {});
  }
  function toggleWindow() {
    if (ui.window.classList.contains("lc-window--hidden")) openWindow();
    else closeWindow();
  }

  // ---------- 窗口模式：小窗 / 全屏 ----------
  var LC_MODE_KEY = "leadchat_window_mode";
  var bootMode = (window.__lc_opts && window.__lc_opts.mode) || "";
  var savedMode = "";
  try { savedMode = localStorage.getItem(LC_MODE_KEY) || ""; } catch (e) { /* 隐私模式 */ }
  var windowMode = bootMode === "fullscreen" || bootMode === "window"
    ? bootMode
    : (savedMode === "fullscreen" ? "fullscreen" : "window");
  function setWindowMode(mode) {
    windowMode = mode === "fullscreen" ? "fullscreen" : "window";
    root.classList.toggle("lc-root--fullscreen", windowMode === "fullscreen");
    if (windowMode === "fullscreen") {
      // 全屏铺满视口：移除拖拽产生的内联定位，避免与全屏 CSS 打架
      ["left", "right", "top", "bottom", "maxHeight"].forEach(function (k) {
        ui.window.style[k] = "";
      });
    } else if (positioned) {
      // 退出全屏：按 FAB 当前位置重新锚定小窗
      var r = ui.fab.getBoundingClientRect();
      placeFab(r.left, r.top);
    }
    ui.fullBtn.innerHTML = windowMode === "fullscreen" ? LC_SVG_COMPRESS : LC_SVG_EXPAND;
    var label = windowMode === "fullscreen" ? "退出全屏" : "全屏显示";
    ui.fullBtn.setAttribute("aria-label", label);
    ui.fullBtn.title = label;
    try { localStorage.setItem(LC_MODE_KEY, windowMode); } catch (e) { /* 忽略 */ }
  }
  function toggleFullscreen() {
    setWindowMode(windowMode === "fullscreen" ? "window" : "fullscreen");
  }
  setWindowMode(windowMode);

  // ---------- 拖拽：浮动按钮与小窗标题栏均可拖动整个挂件 ----------
  var LC_POS_KEY = "leadchat_fab_pos";
  var FAB_SIZE = 56, EDGE = 8;
  var fabDragMoved = false;
  var positioned = false;

  function placeFab(left, top) {
    var vw = document.documentElement.clientWidth;
    var vh = document.documentElement.clientHeight;
    left = Math.max(EDGE, Math.min(left, vw - FAB_SIZE - EDGE));
    top = Math.max(EDGE, Math.min(top, vh - FAB_SIZE - EDGE));

    ui.fab.style.left = left + "px";
    ui.fab.style.top = top + "px";
    ui.fab.style.right = "auto";
    ui.fab.style.bottom = "auto";

    var side = left + FAB_SIZE / 2 < vw / 2 ? "left" : "right";
    root.classList.toggle("lc-root--left", side === "left");

    var winGap = 16, bubGap = 12;
    ui.window.style.top = "auto";
    ui.bubble.style.top = "auto";
    ui.window.style.bottom = (vh - top - FAB_SIZE + winGap) + "px";
    ui.bubble.style.bottom = (vh - top - FAB_SIZE + bubGap) + "px";

    var winW = ui.window.offsetWidth || 360;
    var bubW = ui.bubble.offsetWidth || 240;
    if (side === "right") {
      var right = vw - left - FAB_SIZE;
      ui.window.style.right = right + "px";
      ui.window.style.left = "auto";
      ui.bubble.style.right = right + "px";
      ui.bubble.style.left = "auto";
    } else {
      ui.window.style.left = Math.max(EDGE, Math.min(left, vw - winW - EDGE)) + "px";
      ui.window.style.right = "auto";
      ui.bubble.style.left = Math.max(EDGE, Math.min(left, vw - bubW - EDGE)) + "px";
      ui.bubble.style.right = "auto";
    }

    // 纵向约束：FAB 上方空间不足时压缩小窗高度；连 240px 都没有则让窗口贴视口顶部展开
    var availAbove = top - 16 - EDGE;
    if (availAbove >= 240) {
      ui.window.style.top = "auto";
      ui.window.style.maxHeight = availAbove + "px";
    } else {
      ui.window.style.top = EDGE + "px";
      ui.window.style.bottom = "auto";
      ui.window.style.maxHeight = (vh - EDGE * 2) + "px";
    }

    // 二次修正（仅开窗状态）：标题栏拖动可能把小窗带出视口，按窗口实际边框反向修正一次
    if (!placeFab._fixing && !ui.window.classList.contains("lc-window--hidden")) {
      var wr = ui.window.getBoundingClientRect();
      var shiftX = 0, shiftY = 0;
      if (wr.left < EDGE) shiftX = EDGE - wr.left;
      else if (wr.right > vw - EDGE) shiftX = vw - EDGE - wr.right;
      if (wr.top < EDGE) shiftY = EDGE - wr.top;
      else if (wr.bottom > vh - EDGE) shiftY = vh - EDGE - wr.bottom;
      if (shiftX || shiftY) {
        placeFab._fixing = true;
        placeFab(left + shiftX, top + shiftY);
        placeFab._fixing = false;
        return;
      }
    }
    positioned = true;
  }

  function saveFabPos() {
    var r = ui.fab.getBoundingClientRect();
    try {
      localStorage.setItem(LC_POS_KEY, JSON.stringify({
        left: Math.round(r.left), top: Math.round(r.top)
      }));
    } catch (e) { /* 忽略 */ }
  }

  function bindDrag(handle, onMoveState) {
    var dragging = false, moved = false;
    var startX = 0, startY = 0, origLeft = 0, origTop = 0;
    handle.addEventListener("pointerdown", function (e) {
      if (e.isPrimary === false || e.button !== 0) return;
      // 标题栏上的关闭/全屏按钮不触发拖拽；FAB 自身就是按钮，需放行
      var clickedBtn = e.target.closest ? e.target.closest("button") : null;
      if (clickedBtn && clickedBtn !== handle) return;
      if (root.classList.contains("lc-root--fullscreen")) return;
      var r = ui.fab.getBoundingClientRect();
      dragging = true;
      moved = false;
      onMoveState(false);  // 每次按下先清除上次的"已拖拽"标记，避免残留吞掉本次点击
      startX = e.clientX; startY = e.clientY;
      origLeft = r.left; origTop = r.top;
      try { handle.setPointerCapture(e.pointerId); } catch (err) { /* 旧浏览器 */ }
      root.classList.add("lc-root--dragging");
    });
    handle.addEventListener("pointermove", function (e) {
      if (!dragging) return;
      var dx = e.clientX - startX, dy = e.clientY - startY;
      if (!moved && Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
      moved = true;
      onMoveState(true);
      placeFab(origLeft + dx, origTop + dy);
    });
    function finish(e) {
      if (!dragging) return;
      dragging = false;
      root.classList.remove("lc-root--dragging");
      try { handle.releasePointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
      if (moved) saveFabPos();
    }
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", finish);
  }

  ui.fab.addEventListener("click", function () {
    // 拖拽松手也会触发 click，位移超过阈值时吞掉这次点击
    if (fabDragMoved) { fabDragMoved = false; return; }
    toggleWindow();
  });
  bindDrag(ui.fab, function (m) { fabDragMoved = m; });
  bindDrag(ui.header, function () { /* 标题栏拖动无需抑制点击 */ });
  ui.headerClose.addEventListener("click", closeWindow);
  ui.fullBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    toggleFullscreen();
  });
  ui.bubble.addEventListener("click", openWindow);
  ui.bubbleClose.addEventListener("click", function (e) {
    e.stopPropagation();
    hideBubble();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !ui.window.classList.contains("lc-window--hidden")) closeWindow();
  });
  window.addEventListener("resize", function () {
    if (positioned) {
      var r = ui.fab.getBoundingClientRect();
      placeFab(r.left, r.top);
    }
  });

  // 恢复访客上次放置的位置
  (function restoreFabPos() {
    var saved = null;
    try { saved = JSON.parse(localStorage.getItem(LC_POS_KEY) || "null"); } catch (e) { /* 忽略 */ }
    if (saved && typeof saved.left === "number" && typeof saved.top === "number") {
      placeFab(saved.left, saved.top);
    }
  })();

  // 到达配置秒数后自动弹出欢迎气泡（每次会话一次；delay<=0 关闭）
  if (popupDelay > 0) {
    setTimeout(showBubble, Math.round(popupDelay * 1000));
  }

  // 暴露给 chat.js / embed.js
  window.__lc_ui = {
    appendMessage: appendMessage,
    appendAIRow: appendAIRow,
    showTyping: showTyping,
    hideTyping: hideTyping,
    openWindow: openWindow,
    closeWindow: closeWindow,
    showSuggestions: showSuggestions,
    hideSuggestions: hideSuggestions,
    setMode: setWindowMode,
    toggleFullscreen: toggleFullscreen,
    welcome: welcome,
    ui: ui
  };
}
