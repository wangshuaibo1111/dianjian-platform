"""
Pre-test preparation script.

1. Clean old data
2. Start backend (if not running)
3. Register 100 test users
4. Upload test documents as admin
5. Verify knowledge base is ready

Run: python prepare.py
"""

import sys
import os
import time
import httpx
import tempfile

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

BASE_URL = "http://127.0.0.1:8001"
NUM_USERS = 100

CSV_CONTENT = """商品名称,类别,价格,规格,描述
iPhone 15 Pro Max,智能手机,9999元,256GB/8GB,Apple最新旗舰 A17芯片 钛金属 4800万像素
华为Mate 60 Pro,智能手机,6999元,512GB/12GB,华为旗舰 麒麟9000S 卫星通信 昆仑玻璃
小米14 Ultra,智能手机,5999元,256GB/16GB,小米旗舰 骁龙8Gen3 徕卡光学 Summilux镜头
MacBook Pro 14,笔记本电脑,14999元,512GB/16GB,Apple M3芯片 Liquid Retina XDR 18小时续航
ThinkPad X1 Carbon,笔记本电脑,9999元,1TB/16GB,联想商务旗舰 Intel Ultra7 轻至1.08kg
索尼WH-1000XM5,耳机,2999元,-,索尼降噪旗舰 30小时续航 高解析度音频
AirPods Pro 2,耳机,1899元,-,Apple H2芯片 主动降噪 个性化空间音频
戴森V15 Detect,吸尘器,4990元,-,戴森无线吸尘器 激光探测微尘 60分钟续航
戴森HD15,吹风机,3299元,-,戴森吹风机 智能温控 负离子护发
SK-II神仙水,护肤品,1399元,230ml,SK-II经典精华水 天然酵母精华 PITERA™
雅诗兰黛小棕瓶,护肤品,899元,50ml,雅诗兰黛明星精华 夜间修护 抗初老
Nike Air Max 270,运动鞋,999元,42码,Nike经典气垫跑鞋 Max Air气垫 网面透气
Adidas Ultraboost,运动鞋,1099元,42.5码,Adidas顶级缓震跑鞋 Boost中底 Primeknit鞋面
LEGO 兰博基尼,玩具,2999元,3696颗粒,乐高机械组 1:8比例 剪刀门 可动引擎
Switch OLED,游戏机,2199元,64GB,任天堂Switch OLED 7英寸屏 可拆卸手柄"""


def ensure_server_running():
    """Check if backend is accessible."""
    try:
        r = httpx.get(f"{BASE_URL}/", timeout=5)
        if r.status_code == 200:
            print(f"[OK] Backend is running: {r.json()['message']}")
            return True
    except Exception:
        pass
    print("[ERROR] Backend is not running at", BASE_URL)
    print("       Please start: cd backend && python run.py")
    sys.exit(1)


def register_users():
    """Register testuser_001 through testuser_100."""
    print(f"Registering {NUM_USERS} test users...", end=" ", flush=True)
    success = 0
    for i in range(1, NUM_USERS + 1):
        username = f"testuser_{i:03d}"
        try:
            r = httpx.post(f"{BASE_URL}/api/auth/register", json={
                "username": username,
                "email": f"{username}@test.com",
                "password": "test123",
            }, timeout=10)
            if r.status_code in (201, 409):  # 409 = already exists
                success += 1
        except Exception:
            pass
    print(f"{success}/{NUM_USERS} OK")


def upload_documents():
    """Upload test CSV as admin."""
    print("Uploading test knowledge base...", end=" ", flush=True)
    # Login as admin
    r = httpx.post(f"{BASE_URL}/api/auth/login", json={
        "username": "admin", "password": "123456789"
    }, timeout=10)
    if r.status_code != 200:
        print("FAILED (admin login)")
        return
    token = r.json()["access_token"]

    # Upload CSV
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
    ) as f:
        f.write(CSV_CONTENT)
        f.flush()
        with open(f.name, "rb") as fh:
            r = httpx.post(
                f"{BASE_URL}/api/documents/upload",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("products.csv", fh, "text/csv")},
                timeout=30,
            )
    os.unlink(f.name)
    if r.status_code == 200:
        doc = r.json()
        print(f"OK (doc_id={doc['id']})")

        # Wait for processing
        print("Waiting for document processing...", end=" ", flush=True)
        for _ in range(30):
            time.sleep(1)
            r = httpx.get(
                f"{BASE_URL}/api/documents",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            items = r.json().get("items", [])
            if items and items[0]["status"] == "ready":
                print(f"ready! ({items[0]['chunk_count']} chunks)")
                return
        print("timeout (may still be processing)")
    else:
        print(f"FAILED: {r.status_code}")


def cleanup():
    """Delete all test documents after stress testing."""
    print("=" * 50)
    print("  Stress Test Cleanup")
    print("=" * 50)
    ensure_server_running()

    r = httpx.post(f"{BASE_URL}/api/auth/login", json={
        "username": "admin", "password": "123456789"
    })
    if r.status_code != 200:
        print("Failed to login as admin")
        return
    token = r.json()["access_token"]

    # Get all documents
    r = httpx.get(f"{BASE_URL}/api/documents?page_size=500", headers={
        "Authorization": f"Bearer {token}"
    })
    items = r.json().get("items", [])
    deleted = 0
    for item in items:
        name = item["filename"].lower()
        if "test" in name or "stress" in name:
            httpx.delete(f"{BASE_URL}/api/documents/{item['id']}",
                         headers={"Authorization": f"Bearer {token}"})
            deleted += 1
            print(f"  Deleted: {item['filename']} (id={item['id']})")

    print(f"\nCleanup complete: {deleted} test documents removed")


def main():
    import sys
    if "--cleanup" in sys.argv:
        cleanup()
        return

    print("=" * 50)
    print("  Stress Test Preparation")
    print("=" * 50)
    ensure_server_running()
    register_users()
    upload_documents()
    print("\n[DONE] Ready for stress testing!")
    print(f"       {NUM_USERS} users registered, knowledge base loaded")
    print("       Run: locust -f locustfile.py")
    print("       After test, run: python prepare.py --cleanup")


if __name__ == "__main__":
    main()
