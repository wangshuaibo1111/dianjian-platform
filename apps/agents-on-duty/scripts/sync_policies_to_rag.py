"""把 Agent 的售后政策文档同步到项目二 RAG 服务。

用途：联调栈里 Agent 使用 KNOWLEDGE_BACKEND=remote，但项目二默认语料
是商品/美妆知识；不导入 POL-* 政策时，Agent 会答非所问。本脚本通过
项目二的文档上传接口导入 knowledge_base/POL-*.md，并等待索引完成。

用法（在 agents-on-duty 根目录）：
    python scripts/sync_policies_to_rag.py
    python scripts/sync_policies_to_rag.py --check-only
    python scripts/sync_policies_to_rag.py --visibility internal \\
        --source-dir knowledge_base/internal \\
        --verify-query "客服赔付上限是多少"
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge_base"
DEFAULT_ENV = Path("D:/Code/portfolio-demo/.env")
RAG_URL = "http://127.0.0.1:8001"


def read_env(path: Path, key: str) -> str:
    if not path.exists():
        return ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == key:
            return value.strip().strip('"').strip("'")
    return ""


def admin_headers(secret: str) -> dict:
    token = jwt.encode(
        {
            "sub": "1",
            "username": "admin",
            "role": "admin",
            "type": "access",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
        },
        secret,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def list_documents(client: httpx.Client, headers: dict) -> dict[str, dict]:
    response = client.get(
        "/api/documents", params={"page": 1, "page_size": 100}, headers=headers
    )
    response.raise_for_status()
    return {item["filename"]: item for item in response.json().get("items", [])}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=str(DEFAULT_ENV))
    parser.add_argument("--rag-url", default=RAG_URL)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--visibility", choices=["public", "internal"], default="public")
    parser.add_argument("--source-dir", default=str(KNOWLEDGE_DIR))
    parser.add_argument(
        "--verify-query", default="商品签收后多少天内可以申请退货？"
    )
    args = parser.parse_args()

    secret = read_env(Path(args.env), "RAG_JWT_SECRET_KEY")
    service_token = read_env(Path(args.env), "RAG_SERVICE_TOKEN")
    if not secret:
        print(f"RAG_JWT_SECRET_KEY 未配置：{args.env}", file=sys.stderr)
        return 1
    if not service_token:
        print(f"RAG_SERVICE_TOKEN 未配置：{args.env}", file=sys.stderr)
        return 1

    headers = admin_headers(secret)
    with httpx.Client(base_url=args.rag_url, timeout=120, trust_env=False) as client:
        existing = list_documents(client, headers)
        source_dir = Path(args.source_dir)
        policy_files = sorted(source_dir.glob("POL-*.md"))
        if not policy_files:
            print(f"没有找到政策文档：{source_dir}", file=sys.stderr)
            return 1

        print(
            f"已有文档 {len(existing)} 个；待同步 {args.visibility} 政策 "
            f"{len(policy_files)} 个"
        )
        for path in policy_files:
            current = existing.get(path.name)
            if (
                current
                and current.get("status") == "ready"
                and current.get("visibility") == args.visibility
            ):
                print(f"跳过（已就绪且 {args.visibility}）：{path.name}")
                continue
            if current:
                # 旧版本没有 visibility 或可见范围不一致：删除后按目标范围重建。
                client.delete(
                    f"/api/documents/{current['id']}", headers=headers
                ).raise_for_status()
                print(f"删除旧文档：{path.name}")
            if args.check_only:
                print(f"缺失/未就绪：{path.name}")
                continue
            with path.open("rb") as handle:
                response = client.post(
                    "/api/documents/upload",
                    headers=headers,
                    files={"file": (path.name, handle, "text/markdown")},
                    data={
                        "doc_type": "policy",
                        "visibility": args.visibility,
                        "version": "v1",
                        "is_active": "true",
                    },
                )
            response.raise_for_status()
            print(f"已上传：{path.name} (id={response.json().get('id')})")

        # 等待后台索引完成
        deadline = time.time() + 120
        while not args.check_only:
            docs = list_documents(client, headers)
            pending = [
                name
                for name in (p.name for p in policy_files)
                if not docs.get(name) or docs[name].get("status") != "ready"
            ]
            if not pending:
                break
            if time.time() > deadline:
                print(f"索引等待超时：{pending}", file=sys.stderr)
                return 1
            time.sleep(2)

        response = client.post(
            "/api/search",
            headers={"X-Service-Token": service_token},
            json={
                "query": args.verify_query,
                "top_k": 3,
                "mode": "hybrid_rerank",
                "min_score": 0.55,
                "visibility": args.visibility,
            },
        )
        response.raise_for_status()
        hits = response.json().get("hits", [])
        print("检索校验：", [(hit.get("source"), hit.get("score")) for hit in hits])
        if not hits:
            print("警告：检索结果没有命中任何文档", file=sys.stderr)
            return 1
    print("政策同步完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
