"""Seed the expanded benchmark knowledge base.

The benchmark lives outside the app data directory:
    benchmark/knowledge_base/*.md
    benchmark/eval/dataset.jsonl

Usage (from backend/, with the server running):
    python scripts/seed_benchmark.py --reset --password 123456789 --wait

--reset deletes all existing documents (and their vectors) before uploading,
so the benchmark KB is a clean snapshot instead of being mixed with demo docs.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DEFAULT_DIR = PROJECT_DIR / "benchmark" / "knowledge_base"
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402


def login(base_url: str, username: str, password: str) -> str:
    resp = httpx.post(
        f"{base_url}/api/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"管理员登录失败: {resp.status_code} {resp.text}")
    return resp.json()["access_token"]


def reset_documents(base_url: str, token: str, delay: float = 2.0) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    resp = httpx.get(
        f"{base_url}/api/documents?page_size=100",
        headers=headers,
        timeout=30,
    )
    items = resp.json().get("items", [])
    print(f"  reset: deleting {len(items)} existing documents")
    for item in items:
        httpx.delete(
            f"{base_url}/api/documents/{item['id']}",
            headers=headers,
            timeout=30,
        )
        time.sleep(delay)


def _upload_one(
    base_url: str,
    headers: dict,
    path: Path,
    form_data: dict,
) -> httpx.Response:
    with open(path, "rb") as f:
        return httpx.post(
            f"{base_url}/api/documents/upload",
            headers=headers,
            data=form_data,
            files={"file": (path.name, f, "text/markdown")},
            timeout=60,
        )


def upload_docs(
    base_url: str,
    token: str,
    source_dir: Path,
    delay: float = 7.0,
) -> list[int]:
    headers = {"Authorization": f"Bearer {token}"}
    metadata_path = source_dir / "metadata.json"
    metadata_map = (
        json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata_path.exists()
        else {}
    )
    uploaded: list[int] = []
    for path in sorted(source_dir.glob("*.md")):
        meta = metadata_map.get(path.name, {})
        form_data = {
            "doc_type": meta.get("doc_type") or "general",
            "version": meta.get("version") or "v1",
            "is_active": str(meta.get("is_active", True)).lower(),
        }
        if meta.get("effective_from"):
            form_data["effective_from"] = meta["effective_from"]
        if meta.get("effective_to"):
            form_data["effective_to"] = meta["effective_to"]

        resp = _upload_one(base_url, headers, path, form_data)
        if resp.status_code == 429:
            print("  rate limited, waiting 60s...")
            time.sleep(60)
            resp = _upload_one(base_url, headers, path, form_data)
        if resp.status_code == 200:
            doc = resp.json()
            uploaded.append(doc["id"])
            print(
                f"  uploaded {path.name} (id={doc['id']}, "
                f"{form_data['doc_type']}/{form_data['version']}, "
                f"active={form_data['is_active']})"
            )
        else:
            print(f"  FAILED {path.name}: {resp.status_code} {resp.text}")
        time.sleep(delay)
    return uploaded


def wait_until_ready(base_url: str, token: str, timeout: int = 900) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = httpx.get(
            f"{base_url}/api/documents?page_size=100",
            headers=headers,
            timeout=30,
        )
        items = resp.json().get("items", [])
        pending = [i for i in items if i["status"] in ("pending", "parsing", "embedding")]
        if not pending:
            print(f"  知识库处理完成：{len(items)} 篇文档")
            return
        print(f"  等待 {len(pending)} 篇文档处理...")
        time.sleep(3)
    print("  等待超时，请到知识库页面确认状态")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--username", default=settings.admin_username)
    parser.add_argument("--password", default=settings.admin_password)
    parser.add_argument("--dir", default=str(DEFAULT_DIR))
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--upload-delay", type=float, default=7.0,
                        help="上传间隔秒数，默认 7s（上传限流 10 次/分钟）")
    parser.add_argument("--delete-delay", type=float, default=2.0,
                        help="删除间隔秒数")
    args = parser.parse_args()

    source_dir = Path(args.dir)
    if not source_dir.exists():
        raise SystemExit(f"目录不存在: {source_dir}")

    print(f"Seeding benchmark KB from {source_dir}")
    token = login(args.base_url, args.username, args.password)
    if args.reset:
        reset_documents(args.base_url, token, args.delete_delay)
    upload_docs(args.base_url, token, source_dir, args.upload_delay)
    if args.wait:
        wait_until_ready(args.base_url, token)


if __name__ == "__main__":
    main()
