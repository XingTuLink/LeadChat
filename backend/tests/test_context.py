"""Web Context 清洗服务测试（任务书第 11-13 节安全最小实现）"""
from app.services import context as ctx


def test_sanitize_whitelist_filters_unknown_keys():
    cfg = {"allowed_fields": ["page", "order_id"], "max_keys": 20}
    out = ctx.sanitize_context(
        {"page": "/ticket", "order_id": "O-1", "secret": "x", 1: "numeric-key"}, cfg
    )
    assert out == {"page": "/ticket", "order_id": "O-1"}


def test_sanitize_empty_whitelist_allows_all_scalars():
    out = ctx.sanitize_context({"a": "1", "b": 2, "c": True}, {"allowed_fields": []})
    assert out == {"a": "1", "b": "2", "c": "True"}


def test_sanitize_rejects_nested_and_none():
    out = ctx.sanitize_context(
        {"obj": {"nested": 1}, "arr": [1, 2], "nil": None, "ok": "yes"},
        {"allowed_fields": []},
    )
    assert out == {"ok": "yes"}


def test_sanitize_non_dict_input():
    assert ctx.sanitize_context(None) == {}
    assert ctx.sanitize_context([1, 2]) == {}
    assert ctx.sanitize_context("str") == {}


def test_sanitize_limits_and_lengths():
    # 键数上限：只保留前 20 个
    big = {f"k{i}": str(i) for i in range(25)}
    out = ctx.sanitize_context(big, {"allowed_fields": [], "max_keys": 20})
    assert len(out) == 20

    # 超长键 / 超长值丢弃
    out2 = ctx.sanitize_context(
        {"x" * 51: "v", "long": "v" * 501, "fine": "v" * 500},
        {"allowed_fields": []},
    )
    assert "fine" in out2 and len(out2["fine"]) == 500
    assert "long" not in out2 and "x" * 51 not in out2

    # 空字符串值丢弃
    assert ctx.sanitize_context({"blank": "   "}, {"allowed_fields": []}) == {}


def test_sanitize_rejects_sensitive_keys_and_bad_key_chars():
    out = ctx.sanitize_context(
        {
            "password": "p",
            "user_token": "t",
            "session_id": "s",
            "apiKey": "k",
            "bad:key": "v",
            "bad\nkey": "v",
            "【fake】": "v",
            "order_id": "O-1",
        },
        {"allowed_fields": []},
    )
    # 敏感凭据键即使未配置白名单也拒绝；可伪造结构/指令格式的键名同样拒绝
    assert out == {"order_id": "O-1"}


def test_sanitize_normalizes_values_and_redacts_urls():
    out = ctx.sanitize_context(
        {
            "note": "第一行\n第二行\u200b  结束",
            "page_url": "https://example.com/p?token=abc&plan=pro#access_token=x",
            "page_referrer": "https://ref.example/a?session=xyz&tab=1#frag",
            "referrer": "javascript:alert(1)",
        },
        {"allowed_fields": []},
    )
    # 换行 / 零宽字符被折叠，防止多行伪造上下文结构
    assert out["note"] == "第一行 第二行 结束"
    # URL hash 与敏感查询参数被移除，普通参数保留
    assert out["page_url"] == "https://example.com/p?plan=pro"
    assert out["page_referrer"] == "https://ref.example/a?tab=1"
    # 非 http/https 协议的 URL 值直接丢弃
    assert "referrer" not in out


def test_sanitize_total_char_budget():
    big = {f"k{i}": "v" * 500 for i in range(10)}
    out = ctx.sanitize_context(big, {"allowed_fields": []})
    assert 0 < len(out) < 10
    assert sum(len(k) + len(v) for k, v in out.items()) <= ctx.MAX_TOTAL_CHARS


def test_inject_context_block():
    prompt = "BASE PROMPT"
    injected = ctx.inject_context(prompt, {"order_id": "O-9"})
    assert "BASE PROMPT" in injected
    assert "【业务上下文】" in injected
    # 常见键使用中文标签；值做 JSON 转义并声明为不可信数据
    assert '订单号: "O-9"' in injected
    assert "不可信数据" in injected
    # 空上下文不改写
    assert ctx.inject_context(prompt, None) == prompt
    assert ctx.inject_context(prompt, {}) == prompt


def test_render_page_context_labels():
    block = ctx.render_context_block({
        "page_url": "https://example.com/pricing",
        "page_title": "价格方案",
        "page_referrer": "https://example.com/",
        "custom_field": "keep-raw",
    })
    assert '当前页面 URL: "https://example.com/pricing"' in block
    assert '当前页面标题: "价格方案"' in block
    assert '来源页面: "https://example.com/"' in block
    # 未登记的键保持原样，保证业务自定义字段语义不丢失
    assert '- custom_field: "keep-raw"' in block
    assert "不要主动念出 URL" in block

