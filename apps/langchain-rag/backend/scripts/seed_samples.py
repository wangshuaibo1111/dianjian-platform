"""Upload the after-sales sample documents used by the demo / evaluation set.

Usage (from backend/, with the server running):
    python scripts/seed_samples.py
    python scripts/seed_samples.py --base-url http://127.0.0.1:8001 --wait
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
SAMPLES_DIR = PROJECT_DIR / "data" / "samples"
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


def upload_samples(base_url: str, token: str) -> list[int]:
    headers = {"Authorization": f"Bearer {token}"}
    uploaded: list[int] = []
    for path in sorted(SAMPLES_DIR.glob("*.md")):
        with open(path, "rb") as f:
            resp = httpx.post(
                f"{base_url}/api/documents/upload",
                headers=headers,
                files={"file": (path.name, f, "text/markdown")},
                timeout=60,
            )
        if resp.status_code == 200:
            doc = resp.json()
            uploaded.append(doc["id"])
            print(f"  uploaded {path.name} (id={doc['id']})")
        else:
            print(f"  FAILED {path.name}: {resp.status_code} {resp.text}")
    return uploaded


def wait_until_ready(base_url: str, token: str, timeout: int = 120) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = httpx.get(
            f"{base_url}/api/documents?page_size=100",
            headers=headers,
            timeout=15,
        )
        items = resp.json().get("items", [])
        pending = [i for i in items if i["status"] in ("pending", "parsing", "embedding")]
        if not pending:
            print("  知识库处理完成")
            return
        print(f"  等待 {len(pending)} 个文档处理...")
        time.sleep(3)
    print("  等待超时，请到知识库页面确认状态")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--username", default=settings.admin_username)
    parser.add_argument("--password", default=settings.admin_password)
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()

    print(f"Uploading samples from {SAMPLES_DIR}")
    token = login(args.base_url, args.username, args.password)
    upload_samples(args.base_url, token)
    if args.wait:
        wait_until_ready(args.base_url, token)


if __name__ == "__main__":
    main()
