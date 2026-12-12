"""Optional LLM-as-judge for citation faithfulness.

This is deliberately separate from the retrieval metrics: retrieval quality
and answer faithfulness fail for different reasons, so the report keeps them
apart. Run with --judge; without it the report only contains retrieval /
refusal / latency metrics.
"""
from __future__ import annotations

import json
import re

from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import settings

JUDGE_SYSTEM_PROMPT = """你是一个严格的 RAG 答案审核员。你的任务是判断答案中的事实性结论是否被参考片段支持。

规则：
1. 只依据参考片段判断，不使用你自己的知识。
2. 客套话、结构化连接词不算事实性结论。
3. 如果答案包含参考片段没有的事实、数字或政策，视为不被支持。
4. 只输出 JSON，不要输出 Markdown 代码块或额外解释。"""

JUDGE_USER_PROMPT = """问题：
{question}

参考片段：
<context>
{context}
</context>

答案：
<answer>
{answer}
</answer>

请输出：
{{"faithful": true 或 false, "unsupported_claims": ["..."], "reason": "..."}}"""


async def judge_faithfulness(
    question: str,
    answer: str,
    context: str,
) -> dict:
    """Return {"faithful": bool|None, "unsupported_claims": [...], "reason": str}."""
    if not context.strip():
        return {"faithful": None, "unsupported_claims": [], "reason": "no context"}

    llm = ChatTongyi(
        model=settings.text_model,
        temperature=0,
        dashscope_api_key=settings.dashscope_api_key,
    )
    try:
        response = await llm.ainvoke([
            SystemMessage(content=JUDGE_SYSTEM_PROMPT),
            HumanMessage(content=JUDGE_USER_PROMPT.format(
                question=question,
                context=context,
                answer=answer,
            )),
        ])
        text = response.content if isinstance(response.content, str) else str(response.content)
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return {"faithful": None, "unsupported_claims": [], "reason": "judge returned non-JSON"}
        data = json.loads(match.group(0))
        raw = data.get("faithful")
        if isinstance(raw, str):
            faithful = raw.strip().lower() == "true"
        elif raw is None:
            faithful = None
        else:
            faithful = bool(raw)
        return {
            "faithful": faithful,
            "unsupported_claims": data.get("unsupported_claims") or [],
            "reason": data.get("reason") or "",
        }
    except Exception as exc:
        return {"faithful": None, "unsupported_claims": [], "reason": f"judge error: {exc}"}
