"""
Locust stress test — 100 concurrent users.

Scenarios:
- A (20%): Login → browse conversations
- B (50%): Login → create conversation → send RAG chat → read SSE response
- C (10%): Admin login → upload document
- D (20%): Login → register new user

Run: locust -f locustfile.py --host=http://127.0.0.1:8001
Then open http://localhost:8089, set 100 users, spawn rate 10/s

Before running:
1. python prepare.py   (registers 100 users + uploads docs)
2. Apply mock: set MOCK_DASHSCOPE=1 env var or run with --mock flag
"""

import random
import time
from locust import HttpUser, task, between, events
from locust.exception import StopUser


# ── Mock setup + Auto-cleanup ──────────────────────────────────────

@events.init.add_listener
def setup_mocks(environment, **kwargs):
    """Apply DashScope mocks before any test runs."""
    import os
    if os.environ.get("MOCK_DASHSCOPE", "1") == "1":
        import sys
        sys.path.insert(0, "..")
        try:
            from mock_dashscope import apply_mocks
            apply_mocks()
            print("\n" + "=" * 50)
            print("  [MOCK] DashScope API calls are MOCKED")
            print("=" * 50 + "\n")
        except ImportError:
            print("[WARN] Could not import mock_dashscope — using real API")


@events.quitting.add_listener
def auto_cleanup(environment, **kwargs):
    """Automatically delete test documents after stress test ends."""
    import os, httpx
    print("\n" + "=" * 50)
    print("  Auto-cleanup: removing test documents...")
    print("=" * 50)

    try:
        # Login as admin
        r = httpx.post(
            f"{environment.host}/api/auth/login",
            json={"username": "admin", "password": "123456789"},
            timeout=10,
        )
        if r.status_code != 200:
            print(f"  [cleanup] Admin login failed: {r.status_code}")
            return
        token = r.json()["access_token"]

        # Find and delete test files
        r = httpx.get(
            f"{environment.host}/api/documents?page_size=500",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        items = r.json().get("items", [])
        deleted = 0
        for item in items:
            name = item["filename"].lower()
            if "stress_test" in name or "test" in name:
                httpx.delete(
                    f"{environment.host}/api/documents/{item['id']}",
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=10,
                )
                deleted += 1
                print(f"  [cleanup] Deleted: {item['filename']}")

        print(f"  [cleanup] Done: {deleted} test files removed")
    except Exception as e:
        print(f"  [cleanup] Failed: {e}")


# ── Test user pool ────────────────────────────────────────────────

# 100 pre-registered users (created by prepare.py)
USER_POOL = [f"testuser_{i:03d}" for i in range(1, 101)]


class RAGUser(HttpUser):
    """Simulates a real user browsing the RAG knowledge base Q&A system."""

    wait_time = between(1, 3)  # 1-3 seconds between actions

    def on_start(self):
        """Login on start — pick a random user from the pool."""
        username = random.choice(USER_POOL)
        r = self.client.post("/api/auth/login", json={
            "username": username,
            "password": "test123",
        })
        if r.status_code == 200:
            data = r.json()
            self.token = data["access_token"]
            self.user_id = data["user"]["id"]
            self.username = username
        else:
            # Try registering if login fails
            r = self.client.post("/api/auth/register", json={
                "username": username,
                "email": f"{username}@test.com",
                "password": "test123",
            })
            if r.status_code in (200, 201, 409):
                r2 = self.client.post("/api/auth/login", json={
                    "username": username,
                    "password": "test123",
                })
                if r2.status_code == 200:
                    data = r2.json()
                    self.token = data["access_token"]
                    self.user_id = data["user"]["id"]
                    self.username = username
                    return
            raise StopUser()

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    # ── Scenario A: Browse conversations (20%) ──────────────────

    @task(20)
    def browse_conversations(self):
        """List user's conversations."""
        with self.client.get(
            "/api/conversations",
            headers=self.headers,
            name="/api/conversations [list]",
            catch_response=True,
        ) as r:
            if r.status_code != 200:
                r.failure(f"Got {r.status_code}")

    # ── Scenario B: RAG Chat (50%) ────────────────────────────

    @task(50)
    def rag_chat(self):
        """Full RAG Q&A flow: create conversation → send message → read SSE."""
        # Create conversation
        with self.client.post(
            "/api/conversations",
            headers=self.headers,
            json={"title": "Stress test chat"},
            name="/api/conversations [create]",
            catch_response=True,
        ) as r:
            if r.status_code not in (200, 201):
                r.failure(f"Create conv failed: {r.status_code}")
                return
            conv_id = r.json().get("id", 0)
            if not conv_id:
                return

        # Pick a random product question
        questions = [
            "iPhone 15 Pro Max的价格是多少？",
            "华为Mate 60 Pro有什么特点？",
            "推荐一款降噪耳机",
            "戴森吸尘器的续航时间",
            "SK-II神仙水适合什么肤质？",
            "MacBook Pro的配置是什么？",
            "小米14 Ultra的相机怎么样？",
            "Switch OLED的屏幕尺寸",
        ]

        # Send chat message (streaming SSE)
        question = random.choice(questions)
        with self.client.post(
            f"/api/chat/{conv_id}",
            headers={**self.headers, "Content-Type": "application/json"},
            json={"message": question},
            name="/api/chat [RAG query]",
            catch_response=True,
            timeout=30,
        ) as r:
            if r.status_code != 200:
                r.failure(f"Chat failed: {r.status_code}")
                return

            # Read SSE stream (mock responds within 100ms)
            content = r.text
            if "data: [DONE]" not in content and "data:" not in content:
                r.failure("Invalid SSE response")

    # ── Scenario C: Admin upload (10%) ─────────────────────────

    @task(10)
    def admin_upload(self):
        """Admin uploads a small document."""
        # Login as admin
        r = self.client.post("/api/auth/login", json={
            "username": "admin",
            "password": "123456789",
        }, name="/api/auth/login [admin]")
        if r.status_code != 200:
            return
        admin_token = r.json()["access_token"]

        # Upload a tiny CSV
        files = {
            "file": (
                "stress_test_temp.csv",
                "name,price\nItemX,100\n",
                "text/csv",
            )
        }
        with self.client.post(
            "/api/documents/upload",
            headers={"Authorization": f"Bearer {admin_token}"},
            files=files,
            name="/api/documents/upload [admin]",
            catch_response=True,
            timeout=30,
        ) as r:
            if r.status_code not in (200, 201):
                r.failure(f"Upload failed: {r.status_code}")

    # ── Scenario D: Register new user (20%) ────────────────────

    @task(20)
    def register_user(self):
        """Register a brand new random user."""
        uid = random.randint(10000, 99999)
        username = f"stress_{uid}"
        with self.client.post(
            "/api/auth/register",
            json={
                "username": username,
                "email": f"{username}@test.com",
                "password": "test123",
            },
            name="/api/auth/register [new]",
            catch_response=True,
        ) as r:
            # 409 = already exists (fine), 201/200 = created
            if r.status_code not in (200, 201, 409):
                r.failure(f"Register failed: {r.status_code}")
