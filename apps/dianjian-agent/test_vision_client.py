"""Agent 视觉服务客户端测试。"""

import asyncio

import httpx
import pytest

from knowledge.vision import VisionUnavailableError, describe_images


def _run(coro):
    return asyncio.run(coro)


def test_describe_images_sends_service_token_and_returns_text():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["headers"] = request.headers
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(200, json={"description": "商品外包装破损"})

    text = _run(
        describe_images(
            "商品破损了吗",
            ["data:image/png;base64,AAAA"],
            base_url="http://rag.test",
            service_token="token-1",
            transport=httpx.MockTransport(handler),
        )
    )
    assert text == "商品外包装破损"
    assert seen["path"] == "/api/service/vision/describe"
    assert seen["headers"]["x-service-token"] == "token-1"
    assert '"question":"商品破损了吗"' in seen["body"]


def test_describe_images_rejects_content_moderation():
    def handler(request):
        return httpx.Response(422, json={"detail": "图片内容不合规"})

    with pytest.raises(VisionUnavailableError, match="不合规"):
        _run(
            describe_images(
                "分析",
                ["data:image/png;base64,AAAA"],
                base_url="http://rag.test",
                service_token="token-1",
                transport=httpx.MockTransport(handler),
            )
        )


def test_describe_images_empty_returns_empty():
    assert _run(describe_images("分析", [])) == ""
