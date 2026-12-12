"""项目二视觉服务客户端：售后图片理解 / OCR。"""

from __future__ import annotations

import os

import httpx

DEFAULT_RAG_BASE_URL = "http://127.0.0.1:8001"


class VisionUnavailableError(RuntimeError):
    pass


async def describe_images(
    question: str,
    images: list[str],
    *,
    base_url: str | None = None,
    service_token: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    if not images:
        return ""
    if len(images) > 2:
        raise VisionUnavailableError("一次最多分析 2 张图片")
    token = (
        service_token
        if service_token is not None
        else os.getenv("RAG_SERVICE_TOKEN", "")
    ).strip()
    if not token:
        raise VisionUnavailableError("RAG_SERVICE_TOKEN 未配置，图片分析不可用")
    url = (
        base_url
        if base_url is not None
        else os.getenv("RAG_BASE_URL", DEFAULT_RAG_BASE_URL)
    ).rstrip("/")
    try:
        async with httpx.AsyncClient(
            base_url=url,
            timeout=httpx.Timeout(90.0, connect=5.0),
            transport=transport,
            trust_env=False,
        ) as client:
            response = await client.post(
                "/api/service/vision/describe",
                headers={"X-Service-Token": token},
                json={"question": question or "", "images": images},
            )
    except httpx.HTTPError as exc:
        raise VisionUnavailableError("图片分析服务连接失败") from exc
    if response.status_code == 422:
        raise VisionUnavailableError("图片内容不合规或无法分析，请更换图片")
    if response.status_code != 200:
        detail = ""
        try:
            detail = response.json().get("detail", "")
        except ValueError:
            pass
        raise VisionUnavailableError(
            f"图片分析暂不可用（HTTP {response.status_code}）{('：' + str(detail)) if detail else ''}"
        )
    try:
        return str(response.json().get("description") or "").strip()
    except ValueError as exc:
        raise VisionUnavailableError("图片分析返回了无法解析的响应") from exc
