"""可选重排服务：调用标准 HTTP Rerank API 对混合检索候选重新排序

设计要点：
- 默认不启用：未配置 RERANK_API_URL 时完全沿用 RRF 排序，零额外依赖、离线可用；
- 兼容 Cohere / Jina / 硅基流动等标准接口：请求 {query, documents, top_n, model}，
  响应 results[{index, relevance_score}]；
- 调用失败、超时、响应为空或格式异常时自动回退 RRF 结果，不影响检索可用性；
- 重排只调整候选顺序，不改变片段数量与原有响应结构。
"""
import logging

import httpx

from app.config import settings

logger = logging.getLogger("leadchat.reranker")


async def _request_rerank(query: str, documents: list[str], top_n: int) -> list[dict]:
    """调用外部 Rerank 接口，返回 results 列表（可能是顶层数组或 results 字段）"""
    headers = {"Content-Type": "application/json"}
    if settings.rerank_api_key.strip():
        headers["Authorization"] = f"Bearer {settings.rerank_api_key.strip()}"
    payload: dict = {"query": query, "documents": documents, "top_n": top_n}
    if settings.rerank_model.strip():
        payload["model"] = settings.rerank_model.strip()

    async with httpx.AsyncClient(timeout=settings.rerank_timeout) as client:
        resp = await client.post(settings.rerank_api_url.strip(), json=payload, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        results = data.get("results") or data.get("data") or []
        return results if isinstance(results, list) else []
    return []


def _ranked_rows(results: list[dict], count: int) -> list[tuple[float, int]]:
    """解析并校验 index / 分数，按分数降序返回 (score, index)，去重后按原序兜底"""
    rows: list[tuple[float, int]] = []
    seen: set[int] = set()
    for entry in results:
        if not isinstance(entry, dict):
            continue
        try:
            index = int(entry.get("index"))
            score = float(entry.get("relevance_score", entry.get("score")))
        except (TypeError, ValueError):
            continue
        if index < 0 or index >= count or index in seen:
            continue
        seen.add(index)
        rows.append((score, index))
    rows.sort(key=lambda row: (-row[0], row[1]))
    return rows


def _normalize_rows(rows: list[tuple[float, int]]) -> list[tuple[float, int]]:
    """把分数归一化到 0~1：原生 0~1 分直接保留，其它区间做 min-max"""
    if not rows:
        return []
    scores = [score for score, _ in rows]
    low, high = min(scores), max(scores)
    use_minmax = any(score < 0 or score > 1 for score in scores)
    out: list[tuple[float, int]] = []
    for score, index in rows:
        if use_minmax:
            value = 1.0 if high <= low else (score - low) / (high - low)
        else:
            value = score
        out.append((round(value, 4), index))
    return out


def _mark_rerank(trace: dict | None, status: str) -> None:
    """记录重排状态，供检索 trace 观测"""
    if trace is not None:
        trace["rerank_status"] = status


async def rerank(
    query: str, items: list[dict], limit: int, trace: dict | None = None
) -> list[dict]:
    """对 RRF 候选重新排序；未启用或失败时返回原顺序前 limit 条。"""
    if limit <= 0 or len(items) <= 1 or not settings.rerank_api_url.strip():
        _mark_rerank(trace, "skipped")
        return items[:limit]

    documents = [item.get("content", "") for item in items]
    try:
        results = await _request_rerank(query, documents, limit)
    except Exception as e:  # noqa: BLE001  重排是增强能力，失败必须回退
        logger.warning("重排请求失败，回退 RRF 排序: %s", e)
        _mark_rerank(trace, "fallback")
        return items[:limit]

    rows = _ranked_rows(results, len(items))
    if not rows:
        logger.warning("重排返回空结果或格式异常，回退 RRF 排序")
        _mark_rerank(trace, "fallback")
        return items[:limit]

    out: list[dict] = []
    used: set[int] = set()
    for score, index in _normalize_rows(rows):
        item = dict(items[index])
        item["score"] = score
        out.append(item)
        used.add(index)

    # 接口未返回足够条数时，按 RRF 原顺序补齐，保持返回数量稳定
    if len(out) < limit:
        for index, item in enumerate(items):
            if index in used:
                continue
            out.append(dict(item))
            if len(out) >= limit:
                break
    _mark_rerank(trace, "applied")
    return out[:limit]
