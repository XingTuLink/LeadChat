"""对话引擎：组合 Assistant 配置 + LLM + RAG + 业务信息采集的完整对话流程"""
import json
import logging
import uuid
from datetime import datetime

from sqlalchemy import or_, select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.conversation import Conversation
from app.models.knowledge import KnowledgeDocument
from app.models.message import Message
from app.services import (
    assistant_store,
    config_store,
    context as context_service,
    data_collector,
    llm,
    model_store,
    rag,
)

logger = logging.getLogger("leadchat.chat_engine")


async def get_or_create_conversation(
    session, conversation_id: str | None, website_id: str | None, visitor_id: str | None
) -> tuple[Conversation, bool]:
    """返回 (对话, 是否为本轮新建)。显式 /conversation 接口之外直接发消息也会隐式建对话。"""
    if conversation_id:
        conv = await session.get(Conversation, conversation_id)
        if conv:
            return conv, False
    conv = Conversation(
        id=uuid.uuid4().hex,
        website_id=website_id,
        visitor_id=visitor_id,
        status="active",
    )
    session.add(conv)
    await session.flush()
    return conv, True


def build_system_prompt(cfg: dict, sources: list[dict], show_sources: bool = True) -> str:
    """构建系统提示词：基础模板 + RAG 参考资料

    show_sources=False（助手关闭参考来源展示）时，资料仍参与回答，
    但不编号、不要求标注引用，避免回复里出现访客看不到来源的悬空编号。
    """
    prompt = cfg.get("system_prompt") or ""
    replacements = {
        "company_name": cfg.get("company_name") or "我们",
        "business_description": cfg.get("business_description") or "我们的产品与服务",
        "current_date": datetime.now().strftime("%Y-%m-%d"),
    }
    for key, value in replacements.items():
        prompt = prompt.replace("{" + key + "}", value)

    if sources:
        if show_sources:
            ref_lines = "\n\n".join(
                f"[{i + 1}] (来源: {s.get('filename') or '知识库'})\n{s.get('content', '')}"
                for i, s in enumerate(sources)
            )
            prompt += (
                "\n\n【参考资料】\n" + ref_lines
                + "\n\n请优先依据以上资料回答；资料与问题无关时不要强行引用。"
                + "\n引用规则：若回答使用了某条参考资料，请在对应句子末尾用 [1]、[2] 标注来源编号；"
                "未使用的资料不要标注。"
            )
        else:
            ref_lines = "\n\n".join(
                f"(来源: {s.get('filename') or '知识库'})\n{s.get('content', '')}"
                for s in sources
            )
            prompt += (
                "\n\n【参考资料】\n" + ref_lines
                + "\n\n请优先依据以上资料回答；资料与问题无关时不要强行引用。"
                + "\n回答中不要标注 [数字] 引用编号，也不要向用户提及资料来源或文件名。"
            )
    else:
        prompt += "\n\n【参考资料】（本次未检索到相关内容，请谨慎回答，不确定的信息要诚实告知。）"
    return prompt


async def _resolve_model_cfg(session, assistant) -> dict:
    """解析本轮对话模型：助手指定了模型且存在则用助手的，否则回退全局激活模型。"""
    model_id = assistant_store.get_model_id(assistant)
    if model_id:
        row = await model_store.get_by_id(session, model_id)
        if row is not None:
            return model_store.to_dict(row, masked=False)
        logger.warning(
            "助手 %s 指定的模型 %s 不存在，回退全局激活模型", assistant.id, model_id
        )
    active_model = await model_store.get_active(session)
    if active_model is None:
        raise llm.ModelNotConfiguredError("后台未配置激活的对话模型")
    return model_store.to_dict(active_model, masked=False)


async def _allowed_doc_ids(session, assistant) -> list[str]:
    """助手可检索的文档 ID：inherit=全局共享+本助手文档，only=仅本助手文档。"""
    scope = assistant_store.get_knowledge_scope(assistant)
    stmt = select(KnowledgeDocument.id)
    if scope == "only":
        stmt = stmt.where(KnowledgeDocument.assistant_id == assistant.id)
    else:
        stmt = stmt.where(
            or_(
                KnowledgeDocument.assistant_id.is_(None),
                KnowledgeDocument.assistant_id == assistant.id,
            )
        )
    rows = (await session.execute(stmt)).scalars().all()
    return [str(i) for i in rows]


async def _prepare_turn(
    session,
    conversation_id: str | None,
    message: str,
    visitor_id: str | None,
    website_id: str | None,
    assistant_id: str | None,
    context: dict | None,
) -> dict:
    """对话预处理（流式/非流式共用）：会话、助手、上下文、历史、RAG、采集、LLM 消息组装

    用户消息在此阶段已落库（flush），但事务由调用方负责提交。
    """
    conv, conv_created = await get_or_create_conversation(
        session, conversation_id, website_id, visitor_id
    )

    # 0. 解析助手（缺省/停用/不存在 → 默认助手），叠加运行时配置
    assistant = await assistant_store.resolve_assistant(
        session, assistant_id or conv.assistant_id
    )
    conv.assistant_id = assistant.id
    global_cfg = await config_store.get_all_config(session)
    cfg = await assistant_store.runtime_config(session, assistant, global_cfg)

    # 0.05 对话模型：助手独立模型优先，未配置时继承全局激活模型
    model_cfg = await _resolve_model_cfg(session, assistant)

    # 0.1 业务上下文：白名单清洗后随对话持久化并注入 Prompt
    safe_context = context_service.sanitize_context(
        context, assistant_store.get_context_config(assistant)
    )
    if safe_context:
        conv.context_json = json.dumps(safe_context, ensure_ascii=False)
    elif context is not None:
        # 宿主显式传了空对象或全被过滤，覆盖旧值，避免残留过期上下文
        conv.context_json = None

    # 1. 读取历史（最近 N 轮）
    rows = (
        await session.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .limit(settings.history_rounds * 2)
        )
    ).scalars().all()[::-1]
    history = [
        {"role": r.role, "content": r.content}
        for r in rows
        if r.role in ("user", "assistant")
    ]

    # 2. 保存用户消息
    session.add(Message(conversation_id=conv.id, role="user", content=message))

    # 3. RAG 检索：按助手知识库范围过滤（全局共享 + 本助手专属 / 仅本助手专属）
    retrieval_trace: dict = {}
    try:
        doc_ids = await _allowed_doc_ids(session, assistant)
        sources = await rag.search(message, doc_ids=doc_ids, trace=retrieval_trace)
        # 引用编号与 Prompt 中的 [n] 对齐，并随消息落库，历史回看时编号稳定
        sources = [dict(s, citation=i + 1) for i, s in enumerate(sources)]
    except Exception as e:
        logger.warning("RAG 检索失败: %s", e)
        sources = []
        retrieval_trace = {"strategy": "error", "returned": 0}

    # 4. 对话式业务数据采集（ASK 模式直接跳过）
    collection = await data_collector.run_collection(
        session, conv, message, history, cfg, assistant
    )

    # 5. 调用 LLM 生成回复：Instructions + Business Context + RAG + 采集指令 + History
    # 参考来源可见性由助手配置决定：关闭时资料仍注入，但 Prompt 不要求标注引用
    show_sources = assistant_store.get_show_sources(assistant)
    system_prompt = build_system_prompt(cfg, sources, show_sources=show_sources)
    system_prompt = context_service.inject_context(system_prompt, safe_context)
    system_prompt += data_collector.build_collection_instruction(collection, cfg)
    llm_messages = (
        [{"role": "system", "content": system_prompt}]
        + history
        + [{"role": "user", "content": message}]
    )
    return {
        "conv": conv,
        "assistant": assistant,
        "sources": sources,
        "show_sources": show_sources,
        "retrieval": retrieval_trace,
        "collection": collection,
        "llm_messages": llm_messages,
        "model_cfg": model_cfg,
        # Webhook 事件标志：本轮是否新建对话、是否为该对话首条访客消息
        "conv_created": conv_created,
        "first_message": len(history) == 0,
        "visitor_id": visitor_id,
        "user_message": message,
    }


async def emit_turn_events(prepared: dict) -> None:
    """一轮对话落库提交后触发 Webhook 事件（新建/首条消息/数据收齐）。

    每个对话生命周期事件至多一次：first_message 依据「本轮之前无历史」判定；
    隐式新建对话（访客未调 /conversation 直接发消息）补发 created。
    """
    from app.services import webhook

    conv = prepared["conv"]
    assistant = prepared["assistant"]
    try:
        if prepared.get("conv_created"):
            context_data = None
            if conv.context_json:
                try:
                    context_data = json.loads(conv.context_json)
                except (json.JSONDecodeError, TypeError):
                    context_data = None
            await webhook.emit_event(
                assistant, "conversation.created", conv.id,
                {"visitor_id": prepared.get("visitor_id"), "context": context_data},
            )
        if prepared.get("first_message"):
            await webhook.emit_event(
                assistant, "conversation.first_message", conv.id,
                {"visitor_id": prepared.get("visitor_id"),
                 "message": prepared.get("user_message")},
            )
        collection = prepared.get("collection") or {}
        if collection.get("stage") == "captured":
            await webhook.emit_event(
                assistant, "data.collected", conv.id,
                {"data_type": collection.get("data_type"),
                 "collected_data_id": collection.get("collected_data_id"),
                 "payload": collection.get("draft") or {}},
            )
    except Exception as e:  # noqa: BLE001  事件推送失败不得影响对话主链路
        logger.warning("Webhook 事件触发失败: %s", e)

    # 消息通知（v0.7.2）：助手级邮件 / 企微 / 钉钉，只订阅首条消息与数据收齐
    try:
        from app.services import notifier

        if prepared.get("first_message"):
            await notifier.emit_event(
                assistant, "conversation.first_message", conv.id,
                {"visitor_id": prepared.get("visitor_id"),
                 "message": prepared.get("user_message")},
            )
        collection = prepared.get("collection") or {}
        if collection.get("stage") == "captured":
            await notifier.emit_event(
                assistant, "data.collected", conv.id,
                {"data_type": collection.get("data_type"),
                 "collected_data_id": collection.get("collected_data_id"),
                 "payload": collection.get("draft") or {}},
            )
    except Exception as e:  # noqa: BLE001  通知失败不得影响对话主链路
        logger.warning("消息通知触发失败: %s", e)


def _result_payload(prepared: dict, reply: str) -> dict:
    """组装对话接口统一响应（流式 done 事件与非流式响应共用）"""
    conv, assistant, sources, collection = (
        prepared["conv"], prepared["assistant"], prepared["sources"], prepared["collection"]
    )
    captured = collection.get("stage") == "captured"
    # 助手关闭参考来源展示时不把 sources 返回给访客；落库记录（后台查看）仍完整保留
    visible_sources = sources if prepared.get("show_sources", True) else []
    return {
        "conversation_id": conv.id,
        "assistant_id": assistant.id,
        "reply": reply,
        "sources": visible_sources,
        # 本次检索链路统计（策略、命中数、耗时、降级原因），便于宿主调试
        "retrieval": prepared.get("retrieval") or None,
        # 通用采集结果（data_type 可为 lead/ticket/requirement/appointment/custom）
        "data_captured": captured,
        "data_type": collection.get("data_type") if captured else None,
    }


async def process_message(
    conversation_id: str | None,
    message: str,
    visitor_id: str | None = None,
    website_id: str | None = None,
    assistant_id: str | None = None,
    context: dict | None = None,
) -> dict:
    """处理一条用户消息，返回 AI 回复与业务信息采集状态（非流式）"""
    async with AsyncSessionLocal() as session:
        try:
            prepared = await _prepare_turn(
                session, conversation_id, message, visitor_id, website_id, assistant_id, context
            )
        except llm.ModelNotConfiguredError:
            # 未配置/激活模型：本次会话不提交，返回友好提示
            return {
                "conversation_id": None,
                "assistant_id": "default",
                "reply": "抱歉，AI 助手尚未配置完成，请稍后再试。",
                "sources": [],
                "retrieval": None,
                "data_captured": False,
                "data_type": None,
            }
        try:
            reply = await llm.chat_completion(
                prepared["llm_messages"], model_cfg=prepared["model_cfg"]
            )
        except llm.ModelNotConfiguredError:
            reply = "抱歉，AI 助手尚未配置完成，请稍后再试。"
        except Exception as e:
            logger.exception("LLM 调用失败: %s", e)
            reply = "抱歉，AI服务暂时不可用，请稍后再试。"

        # 6. 保存 AI 消息并提交
        conv = prepared["conv"]
        session.add(
            Message(
                conversation_id=conv.id,
                role="assistant",
                content=reply,
                sources=prepared["sources"] or None,
            )
        )
        conv.updated_at = datetime.now()
        await session.commit()

        # 业务事务提交后再触发事件，确保接入方回查时数据已落库
        await emit_turn_events(prepared)
        return _result_payload(prepared, reply)


async def process_message_stream(
    conversation_id: str | None,
    message: str,
    visitor_id: str | None = None,
    website_id: str | None = None,
    assistant_id: str | None = None,
    context: dict | None = None,
):
    """流式处理一条用户消息。

    产出 (event, data) 二元组：
      ("meta",  {conversation_id, assistant_id})  —— 首个事件，可立即确定会话
      ("delta", {content})                        —— 逐 token 文本增量
      ("done",  {reply, sources, data_captured, …})—— 完整回复与采集结果
      ("error", {message})                        —— 预处理阶段致命错误
    客户端断开时生成器被取消，已生成的部分回复仍尽力落库（finally 提交）。
    """
    async with AsyncSessionLocal() as session:
        try:
            prepared = await _prepare_turn(
                session, conversation_id, message, visitor_id, website_id, assistant_id, context
            )
        except Exception as e:  # noqa: BLE001
            logger.exception("流式对话预处理失败: %s", e)
            yield "error", {"message": "服务暂时不可用，请稍后再试。"}
            return

        conv = prepared["conv"]
        yield "meta", {"conversation_id": conv.id, "assistant_id": prepared["assistant"].id}

        parts: list[str] = []
        committed = False

        events_emitted = False

        async def _persist(text: str) -> None:
            nonlocal events_emitted
            session.add(
                Message(
                    conversation_id=conv.id,
                    role="assistant",
                    content=text,
                    sources=prepared["sources"] or None,
                )
            )
            conv.updated_at = datetime.now()
            await session.commit()
            # 正常完成与断连兜底都经过 _persist，用标志保证事件只触发一次
            if not events_emitted:
                events_emitted = True
                await emit_turn_events(prepared)

        try:
            stream_failed = False
            try:
                async for piece in llm.chat_completion_stream(
                    prepared["llm_messages"], model_cfg=prepared["model_cfg"]
                ):
                    parts.append(piece)
                    yield "delta", {"content": piece}
            except Exception as e:  # noqa: BLE001
                logger.exception("LLM 流式调用失败: %s", e)
                stream_failed = True

            if stream_failed:
                if parts:
                    # 已有部分输出：保留已产出内容，追加降级提示，不假装完整
                    parts.append("\n\n（连接中断，回复可能不完整，请重试）")
                    yield "delta", {"content": "\n\n（连接中断，回复可能不完整，请重试）"}
                else:
                    fallback = "抱歉，AI服务暂时不可用，请稍后再试。"
                    parts.append(fallback)
                    yield "delta", {"content": fallback}

            reply = "".join(parts)
            try:
                await _persist(reply)
            except Exception as e:  # noqa: BLE001
                logger.exception("流式回复落库失败: %s", e)
            committed = True
            yield "done", _result_payload(prepared, reply)
        finally:
            # 客户端中途断开（GeneratorExit）：尽力把已产出的部分回复落库，此处不允许再 yield
            if not committed and parts:
                try:
                    await _persist("".join(parts))
                except Exception as e:  # noqa: BLE001
                    logger.warning("断连后部分回复落库失败: %s", e)
