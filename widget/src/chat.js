/**
 * LeadChat Widget - 聊天核心逻辑
 */
var LC_CONVERSATION_KEY = "leadchat_conversation_id";
var LC_VISITOR_KEY = "leadchat_visitor_id";

var LC_STATE = {
  conversationId: null,
  visitorId: null,
  assistantId: null,
  context: null,
  autoContext: true,
  sending: false,
  greeted: false,
  convCreatedEmitted: false
};

function lcUUID() {
  if (window.crypto && crypto.randomUUID) {
    try { return crypto.randomUUID(); } catch (e) { /* 降级 */ }
  }
  return "lc-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
}

function lcStorageGet(key) {
  try { return localStorage.getItem(key); } catch (e) { return null; }
}
function lcStorageSet(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* 忽略 */ }
}

function onWindowOpened() {
  // 仅在首次打开窗口时执行（幂等守卫）
  if (LC_STATE.greeted) return;
  LC_STATE.greeted = true;
  var welcome = (__lc_ui && __lc_ui.welcome) || "您好，请问有什么可以帮您吗？";

  if (!LC_STATE.conversationId) {
    // 全新访客：直接展示欢迎语 + 快捷问题
    __lc_ui.appendMessage(false, welcome);
    lcShowSuggestions();
    return;
  }
  apiGetMessages(LC_STATE.conversationId)
    .then(function (res) {
      var msgs = res.messages || [];
      if (!msgs.length) {
        // 新会话无历史：第一条自动显示欢迎语 + 快捷问题
        __lc_ui.appendMessage(false, welcome);
        lcShowSuggestions();
      } else {
        msgs.forEach(function (m) {
          if (m.role === "user") __lc_ui.appendMessage(true, m.content);
          else if (m.role === "assistant") __lc_ui.appendMessage(false, m.content, m.sources || []);
        });
      }
    })
    .catch(function () { __lc_ui.appendMessage(false, welcome); });
}

// 快捷问题只在「确认是全新对话」时展示（历史回放时展示没有意义）
function lcShowSuggestions() {
  if (__lc_ui && __lc_ui.showSuggestions) __lc_ui.showSuggestions();
}

// 客户端事件订阅（v0.6.4）：由 embed.js 注册 window.__lc_emit
function lcEmit(name, data) {
  if (typeof window.__lc_emit === "function") window.__lc_emit(name, data || {});
}

/** 本轮实际发送的上下文：自动页面信息 + 宿主上下文（宿主优先，可关闭自动采集） */
function lcEffectiveContext() {
  if (LC_STATE.autoContext === false) return LC_STATE.context;
  return lcMergeContexts(lcCollectPageContext(), LC_STATE.context);
}

function lcSendMessage() {
  var ui = __lc_ui.ui;
  var text = ui.input.value.trim();
  if (!text || LC_STATE.sending) return;
  if (__lc_ui.hideSuggestions) __lc_ui.hideSuggestions();
  lcEmit("message.sent", { message: text });
  LC_STATE.sending = true;
  ui.sendBtn.disabled = true;
  ui.input.value = "";

  __lc_ui.appendMessage(true, text);
  var typing = __lc_ui.showTyping();
  var typingVisible = true;
  var streamRow = null;
  var acc = "";
  var settled = false;

  function hideTypingOnce() {
    if (typingVisible) { __lc_ui.hideTyping(typing); typingVisible = false; }
  }
  function showTypingAgain() {
    if (!typingVisible) { typing = __lc_ui.showTyping(); typingVisible = true; }
  }
  function rememberConv(res) {
    if (res.conversation_id) {
      var isNew = !LC_STATE.conversationId;
      LC_STATE.conversationId = res.conversation_id;
      lcStorageSet(LC_CONVERSATION_KEY, res.conversation_id);
      // 首次拿到服务端对话 ID（meta/done/非流式都会到这里，仅触发一次）
      if (isNew && !LC_STATE.convCreatedEmitted) {
        LC_STATE.convCreatedEmitted = true;
        lcEmit("conversation.created", {
          conversationId: res.conversation_id,
          assistantId: res.assistant_id || LC_STATE.assistantId || null
        });
      }
    }
    if (res.assistant_id) LC_STATE.assistantId = res.assistant_id;
  }
  function emitReply(res) {
    // 一轮回复完成；data_captured=true 时额外派发数据收齐事件
    lcEmit("reply.received", res || {});
    if (res && res.data_captured) {
      lcEmit("data.collected", {
        dataType: res.data_type || null,
        conversationId: res.conversation_id || LC_STATE.conversationId || null
      });
    }
  }
  // 非流式兜底：旧后端 / 代理不支持 SSE / 流式中途断开 时走原链路
  function fallbackNonStream() {
    return apiSendChat(
      LC_STATE.conversationId, text, LC_STATE.visitorId, LC_STATE.assistantId, lcEffectiveContext()
    )
      .then(function (res) {
        rememberConv(res);
        // 业务数据在对话中由 AI 自动收集，无需弹窗表单；收集成功时回复中已含确认话术
        __lc_ui.appendMessage(false, res.reply, res.sources || []);
        emitReply(res);
      })
      .catch(function () {
        __lc_ui.appendMessage(false, "网络异常，请稍后再试。");
      });
  }

  var payload = lcChatPayload(
    LC_STATE.conversationId, text, LC_STATE.visitorId, LC_STATE.assistantId, lcEffectiveContext()
  );
  apiStreamChat(payload, {
    onmeta: function (d) { rememberConv(d); },
    ondelta: function (d) {
      if (!streamRow) {
        hideTypingOnce();
        streamRow = __lc_ui.appendAIRow();
      }
      acc += d.content || "";
      streamRow.setText(acc);
    },
    ondone: function (d) {
      settled = true;
      hideTypingOnce();
      rememberConv(d);
      if (streamRow) {
        streamRow.setText(d.reply || acc);
        streamRow.setSources(d.sources || []);
      } else {
        // 极短回复可能整段在一个 chunk 后直接 done，也可能无 delta
        __lc_ui.appendMessage(false, d.reply || "", d.sources || []);
      }
      emitReply(d);
    },
    onerror: function () { throw new Error("stream error event"); }
  })
    .then(function () {
      // 连接正常结束但没收到 done（被代理截断等）：按失败处理，回退非流式
      if (!settled) throw new Error("stream ended without done");
    })
    .catch(function () {
      if (settled) return;
      if (streamRow && streamRow.el.parentNode) {
        streamRow.el.parentNode.removeChild(streamRow.el);
      }
      streamRow = null;
      acc = "";
      showTypingAgain();
      return fallbackNonStream().then(function () { hideTypingOnce(); });
    })
    .then(function () {
      hideTypingOnce();
      LC_STATE.sending = false;
      ui.sendBtn.disabled = false;
      ui.input.focus();
    });
}

function initChat() {
  LC_STATE.conversationId = lcStorageGet(LC_CONVERSATION_KEY);
  LC_STATE.visitorId = lcStorageGet(LC_VISITOR_KEY);
  // v0.4：嵌入初始化传入的助手 ID 与宿主业务上下文
  var bootOpts = window.__lc_opts || {};
  LC_STATE.assistantId = bootOpts.assistant || null;
  LC_STATE.autoContext = bootOpts.autoContext !== false;
  LC_STATE.context = bootOpts.context && typeof bootOpts.context === "object" ? bootOpts.context : null;
  if (!LC_STATE.visitorId) {
    LC_STATE.visitorId = lcUUID();
    lcStorageSet(LC_VISITOR_KEY, LC_STATE.visitorId);
  }

  var ui = __lc_ui.ui;
  ui.sendBtn.addEventListener("click", lcSendMessage);
  ui.input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      lcSendMessage();
    }
  });
}
