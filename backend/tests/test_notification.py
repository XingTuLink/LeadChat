"""消息通知测试（v0.7.2）

覆盖：
- 配置规范化：事件白名单、邮箱校验、机器人 URL 校验、无可用渠道时关闭
- 消息内容：首条消息 / 数据收齐
- 调度：事件订阅过滤、多渠道分发、未配置 SMTP 时跳过邮件
- 投递重试：前两次失败、第三次成功
- 对话触发：首条消息通知端到端（投递打桩，不发真实网络请求）
- API 往返：助手级通知配置读写
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.config import settings
from app.services import assistant_store, notifier

pytestmark = pytest.mark.asyncio(loop_scope="session")

WECOM_URL = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test"


async def _drain_tasks(ticks: int = 6):
    for _ in range(ticks):
        await asyncio.sleep(0.05)


def _assistant(cfg: dict) -> SimpleNamespace:
    return SimpleNamespace(id="notify-test", name="通知助手",
                           notification_config=json.dumps(cfg, ensure_ascii=False))


# ---------- 配置规范化 ----------

async def test_normalize_notification_config():
    assert assistant_store.normalize_notification_config(None)["enabled"] is False

    ok = assistant_store.normalize_notification_config({
        "enabled": True,
        "events": ["conversation.first_message", "bad.event", "conversation.first_message"],
        "email": {"enabled": True, "to": ["a@example.com", "bad", "a@example.com"]},
        "wecom": {"enabled": True, "webhook_url": " " + WECOM_URL + " "},
        "dingtalk": {"enabled": True, "webhook_url": "https://oapi.dingtalk.com/robot/send?x=1",
                     "secret": " SEC "},
    })
    assert ok["enabled"] is True
    assert ok["events"] == ["conversation.first_message"]
    assert ok["email"] == {"enabled": True, "to": ["a@example.com"]}
    assert ok["wecom"] == {"enabled": True, "webhook_url": WECOM_URL}
    assert ok["dingtalk"]["secret"] == "SEC"

    # 无有效收件人 / 非 http(s) 地址 → 对应渠道关闭
    invalid = assistant_store.normalize_notification_config({
        "enabled": True,
        "email": {"enabled": True, "to": ["bad"]},
        "wecom": {"enabled": True, "webhook_url": "ftp://x"},
        "dingtalk": {"enabled": True, "webhook_url": ""},
    })
    assert invalid["enabled"] is False

    # 总开关关闭 / 无任何可用渠道 → 关闭态
    assert assistant_store.normalize_notification_config({
        "enabled": False,
        "wecom": {"enabled": True, "webhook_url": WECOM_URL},
    })["enabled"] is False
    assert assistant_store.normalize_notification_config({
        "enabled": True,
        "email": {"enabled": False, "to": ["a@example.com"]},
    })["enabled"] is False


async def test_notification_config_roundtrip(client, admin_headers):
    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": "notify-cfg", "name": "通知配置助手", "scenario": "general",
        "notification_config": {
            "enabled": True, "events": ["data.collected"],
            "wecom": {"enabled": True, "webhook_url": WECOM_URL},
        },
    })
    assert resp.status_code == 201, resp.text
    cfg = resp.json()["notification_config"]
    assert cfg["enabled"] is True
    assert cfg["events"] == ["data.collected"]
    assert cfg["wecom"]["enabled"] is True

    # 关闭后不落库，读回默认关闭态
    resp = await client.put("/api/assistants/notify-cfg", headers=admin_headers, json={
        "notification_config": {"enabled": False, "wecom": {"enabled": True,
                                                           "webhook_url": WECOM_URL}},
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["notification_config"]["enabled"] is False


# ---------- 消息内容与调度 ----------

async def test_build_message_first_message_and_collected():
    subject, text, _ = notifier.build_message(
        "客服助手", "conversation.first_message", "conv1",
        {"visitor_id": "v1", "message": "怎么退款？"},
    )
    assert subject == "[LeadChat] 客服助手：新访客提问"
    assert "怎么退款？" in text and "conv1" in text and "v1" in text

    subject, text, markdown = notifier.build_message(
        "销售助手", "data.collected", "conv2",
        {"data_type": "lead", "payload": {"name": "张三", "phone": "13800000000"}},
    )
    assert subject == "[LeadChat] 销售助手：采集到 lead 数据"
    assert "name：张三" in text and "phone：13800000000" in text
    assert markdown.startswith("**助手「销售助手」采集到业务数据（lead）**")


async def test_schedule_emit_filters_event_and_channels(monkeypatch):
    sent: list[str] = []

    async def fake_deliver(channel, cfg, subject, text, markdown, assistant_id):
        sent.append(channel)

    monkeypatch.setattr(notifier, "_deliver", fake_deliver)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")

    cfg = {
        "enabled": True, "events": ["data.collected"],
        "email": {"enabled": True, "to": ["a@example.com"]},
        "wecom": {"enabled": True, "webhook_url": WECOM_URL},
        "dingtalk": {"enabled": True, "webhook_url": "https://oapi.dingtalk.com/robot/send?x=1",
                     "secret": ""},
    }
    assistant = _assistant(cfg)

    # 未订阅首条消息事件：不投递
    await notifier.emit_event(assistant, "conversation.first_message", "c1", {"message": "hi"})
    await _drain_tasks()
    assert sent == []

    # 数据收齐：三个渠道各一次
    await notifier.emit_event(assistant, "data.collected", "c1",
                              {"data_type": "lead", "payload": {"name": "张三"}})
    await _drain_tasks()
    assert sent == ["email", "wecom", "dingtalk"]


async def test_schedule_emit_skips_email_without_smtp(monkeypatch):
    sent: list[str] = []

    async def fake_deliver(channel, cfg, subject, text, markdown, assistant_id):
        sent.append(channel)

    monkeypatch.setattr(notifier, "_deliver", fake_deliver)
    monkeypatch.setattr(settings, "smtp_host", "")

    assistant = _assistant({
        "enabled": True,
        "email": {"enabled": True, "to": ["a@example.com"]},
        "wecom": {"enabled": True, "webhook_url": WECOM_URL},
    })
    await notifier.emit_event(assistant, "conversation.first_message", "c2", {"message": "hi"})
    await _drain_tasks()
    assert sent == ["wecom"]


async def test_deliver_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    async def flaky_wecom(url, markdown):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("robot busy")

    monkeypatch.setattr(notifier, "_send_wecom", flaky_wecom)
    monkeypatch.setattr(notifier, "RETRY_BACKOFF", (0, 0, 0))

    await notifier._deliver(
        "wecom", {"enabled": True, "webhook_url": WECOM_URL},
        "subject", "text", "markdown", "notify-test",
    )
    assert calls["n"] == 3


async def test_dingtalk_url_signature():
    url = notifier._dingtalk_url("https://oapi.dingtalk.com/robot/send?access_token=t", "SEC")
    assert "timestamp=" in url and "sign=" in url
    assert notifier._dingtalk_url("https://x/send", "") == "https://x/send"


# ---------- 对话触发（端到端，投递打桩） ----------

async def test_first_message_triggers_notification(client, admin_headers, monkeypatch):
    async def fake_stream(messages, **kwargs):
        yield "收到"

    monkeypatch.setattr("app.services.llm.chat_completion_stream", fake_stream)

    sent: list[dict] = []

    async def fake_deliver(channel, cfg, subject, text, markdown, assistant_id):
        sent.append({"channel": channel, "subject": subject, "text": text,
                     "assistant_id": assistant_id})

    monkeypatch.setattr(notifier, "_deliver", fake_deliver)

    resp = await client.post("/api/assistants", headers=admin_headers, json={
        "id": "notify-chat", "name": "接待助手", "scenario": "general",
        "notification_config": {
            "enabled": True,
            "wecom": {"enabled": True, "webhook_url": WECOM_URL},
        },
    })
    assert resp.status_code == 201, resp.text

    async with client.stream(
        "POST", "/api/chat/message/stream",
        json={"message": "你们支持退款吗", "assistant_id": "notify-chat",
              "visitor_id": "v-notify"},
    ) as stream:
        assert stream.status_code == 200
        await stream.aread()

    await _drain_tasks()
    assert len(sent) == 1
    assert sent[0]["channel"] == "wecom"
    assert sent[0]["assistant_id"] == "notify-chat"
    assert "你们支持退款吗" in sent[0]["text"]
