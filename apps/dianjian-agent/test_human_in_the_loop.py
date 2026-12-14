"""阶段二人工接管回路的图级与 API 级测试。

覆盖：interrupt 暂停、Command 恢复、重启恢复边界、
状态机防重复审批、角色门控、审计记录与幂等保护。
图级测试用可编排假响应的 FakeLLM 驱动完整 LangGraph；
API 级测试用 dependency_overrides 注入带角色的调用方。
"""

import asyncio
import json
import uuid

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

import api.main as api_main
from agents.supervisor import create_supervisor_graph
from auth.security import get_current_user
from memory.working_memory import WorkingMemory
from storage import after_sales as svc


def _compliance_reply(passed: bool) -> str:
    return json.dumps(
        {
            "passed": passed,
            "risk_level": "low" if passed else "medium",
            "violations": [] if passed else ["fake violation"],
            "suggestions": [],
        },
        ensure_ascii=False,
    )


class FakeLLM:
    """严格按调用顺序回放响应：工具调用 → 小结 → 合规 → 合成。

    响应必须用 AIMessage：ticket_handler 会把第一轮响应塞回
    messages 再喂给 LLM，非 BaseMessage 对象会炸序列化。
    """

    def __init__(self, responses: list[AIMessage]):
        self.responses = list(responses)
        self.calls = 0

    def bind_tools(self, tools, **kwargs):
        return self

    async def ainvoke(self, messages, **kwargs):
        response = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        return response


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    import auth.database as auth_database
    import memory.working_memory as working_memory_module
    from storage.mysql_store import MySQLUnavailableError

    monkeypatch.setenv("AFTER_SALES_DB_PATH", str(tmp_path / "after_sales.sqlite3"))
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setattr(auth_database, "DATABASE_PATH", tmp_path / "auth.sqlite3")
    auth_database.init_database()

    class OfflineMySQL:
        def __getattr__(self, name):
            def unavailable(*args, **kwargs):
                raise MySQLUnavailableError("isolated test")

            return unavailable

    monkeypatch.setattr(working_memory_module, "mysql_store", OfflineMySQL())
    return tmp_path / "after_sales.sqlite3"


def _order_for(user: str = "user-a") -> dict:
    return next(item for item in svc.list_orders(user) if item["status"] == "delivered")


def _refund_llm(
    order_id: str, final_reply: str = "客服已批准您的退款申请，感谢耐心等待。"
) -> FakeLLM:
    return FakeLLM(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "refund_apply",
                        "args": {"order_id": order_id, "reason": "划痕"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="已为您提交退款申请，等待人工审核。"),
            AIMessage(content=_compliance_reply(True)),
            AIMessage(content=final_reply),
        ]
    )


def _initial_state(session_id: str) -> dict:
    return {
        "messages": [HumanMessage(content="申请退款")],
        "user_id": "user-a",
        "session_id": session_id,
        "intent": "",
        "current_agent": "",
        "final_response": "",
        "compliance_passed": False,
        "compliance_reason": "",
        "compliance_retries": 0,
        "sub_results": {},
        "pending_handoff": {},
        "handoff_decision": {},
    }


def _pause_graph(order_id: str, session_id: str | None = None, checkpointer=None):
    """驱动图走到 human_review 并暂停，返回 (graph, config, session_id)。"""
    session_id = session_id or f"s-{uuid.uuid4().hex[:10]}"
    from auth.database import save_session_owner

    save_session_owner(session_id, "user-a")
    graph = create_supervisor_graph(
        _refund_llm(order_id),
        None,
        WorkingMemory(redis_url=None),
        None,
        checkpointer=checkpointer,
    )
    config = {"configurable": {"thread_id": session_id}}
    result = asyncio.run(graph.ainvoke(_initial_state(session_id), config=config))
    assert result.get("__interrupt__"), "创建待审核退款单后应暂停等待人工"
    return graph, config, session_id


def test_refund_request_pauses_graph_for_human_review(isolated_db):
    """Agent 创建待审核退款单 → 合规通过 → 图暂停在 human_review。"""
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])

    state = asyncio.run(graph.aget_state(config))
    assert state.next == ("human_review",)
    assert state.values["pending_handoff"]["order_id"] == order["order_id"]
    assert state.values["pending_handoff"]["refund_id"]

    refund = svc.list_refunds("user-a")[0]
    assert refund["status"] == "pending_review"
    assert refund["session_id"] == session_id, "退款单应记录发起会话，供恢复定位线程"

    proposal = state.values["action_proposal"]
    assert proposal["proposal_id"].startswith("AP-")
    assert proposal["content_hash"]
    assert proposal["ttl"] == 900
    stored = svc.get_refund_review(state.values["pending_handoff"]["refund_id"])
    assert stored["content_hash"] == proposal["content_hash"]

    payload = state.tasks[0].interrupts[0].value
    assert payload["proposal_id"] == proposal["proposal_id"]
    assert payload["content_hash"] == proposal["content_hash"]


def test_synthesizer_approve_does_not_claim_demo_mode():
    """批准话术不再预设“未执行真实退款”，由 Java 执行结果补充。"""
    from agents.synthesizer import SynthesizerAgent

    result = asyncio.run(
        SynthesizerAgent(None).process(
            {"handoff_decision": {"action": "approve"}, "sub_results": {}}
        )
    )

    assert "批准" in result["final_response"]
    assert "未执行真实退款" not in result["final_response"]


def test_guardrail_rejection_creates_no_proposal(isolated_db):
    """guardrail 拦截后：不创建提案、不进入 HITL、不产生任何退款记录。"""
    llm = _refund_llm("NOT-MY-ORDER")
    graph = create_supervisor_graph(
        llm, None, WorkingMemory(redis_url=None), None
    )
    session_id = f"s-{uuid.uuid4().hex[:10]}"
    config = {"configurable": {"thread_id": session_id}}
    result = asyncio.run(
        graph.ainvoke(_initial_state(session_id), config=config)
    )

    assert not result.get("__interrupt__")
    assert not result.get("pending_handoff")
    assert svc.list_refunds("user-a") == []
    tool_results = result["sub_results"]["ticket_handler_tool_results"]
    assert tool_results[0]["error_type"] == "guardrail"
    assert tool_results[0]["result"]["error"] == "guardrail_rejected"


def test_refund_reaches_interrupt_without_another_model_call(isolated_db):
    order = _order_for()
    llm = _refund_llm(order["order_id"])
    original = llm.ainvoke

    async def fail_after_first(messages, **kwargs):
        if llm.calls:
            raise RuntimeError("model unavailable after refund creation")
        return await original(messages, **kwargs)

    llm.ainvoke = fail_after_first
    graph = create_supervisor_graph(llm, None, WorkingMemory(redis_url=None), None)
    config = {"configurable": {"thread_id": "no-second-model"}}
    result = asyncio.run(
        graph.ainvoke(_initial_state("no-second-model"), config=config)
    )
    assert result.get("__interrupt__")
    assert llm.calls == 1


def test_approve_resumes_graph_and_finalizes_state(isolated_db):
    """批准：状态机落库 → Command 恢复 → 合成答复反映决定。"""
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    refund = svc.list_refunds("user-a")[0]

    assert (
        svc.record_refund_decision(refund["id"], "approve", "包装完好", "ops-1")[
            "status"
        ]
        == "approved"
    )
    result = asyncio.run(
        graph.ainvoke(
            Command(
                resume={"action": "approve", "note": "包装完好", "operator": "ops"}
            ),
            config=config,
        )
    )
    assert "批准" in result["final_response"]
    assert result["handoff_decision"]["action"] == "approve"
    assert svc.list_refunds("user-a")[0]["status"] == "approved"
    actions = svc.list_refund_actions(refund["id"])
    assert (
        len(actions) == 1
        and actions[0]["action"] == "approve"
        and actions[0]["operator_id"] == "ops-1"
    )


def test_reject_decision_produces_rejection(isolated_db):
    """拒绝：退款单与工单同转 rejected，恢复后答复告知拒绝。"""
    order = _order_for()
    graph = create_supervisor_graph(
        _refund_llm(order["order_id"], final_reply="很抱歉，您的退款申请未通过审核。"),
        None,
        WorkingMemory(redis_url=None),
        None,
    )
    config = {"configurable": {"thread_id": "s-reject"}}
    asyncio.run(graph.ainvoke(_initial_state("s-reject"), config=config))
    refund = svc.list_refunds("user-a")[0]

    svc.record_refund_decision(refund["id"], "reject", "超过演示规则", "ops-1")
    result = asyncio.run(
        graph.ainvoke(
            Command(
                resume={"action": "reject", "note": "超过演示规则", "operator": "ops"}
            ),
            config=config,
        )
    )
    assert "拒绝" in result["final_response"] or "未通过" in result["final_response"]
    assert svc.list_refunds("user-a")[0]["status"] == "rejected"


def test_need_info_keeps_refund_pending_and_ticket_processing(isolated_db):
    """需补充信息：申请保持 pending_review，工单转 processing。"""
    order = _order_for()
    graph = create_supervisor_graph(
        _refund_llm(order["order_id"], final_reply="请补充商品照片和包装状态。"),
        None,
        WorkingMemory(redis_url=None),
        None,
    )
    config = {"configurable": {"thread_id": "s-info"}}
    asyncio.run(graph.ainvoke(_initial_state("s-info"), config=config))
    refund = svc.list_refunds("user-a")[0]

    result = svc.record_refund_decision(
        refund["id"], "need_info", "请提供商品照片", "ops-1"
    )
    assert result["status"] == "pending_review"
    resumed = asyncio.run(
        graph.ainvoke(
            Command(
                resume={
                    "action": "need_info",
                    "note": "请提供商品照片",
                    "operator": "ops",
                }
            ),
            config=config,
        )
    )
    assert "补充" in resumed["final_response"]
    with svc._connect() as db:
        ticket_status = db.execute(
            "SELECT status FROM refund_tickets WHERE refund_id = ?", (refund["id"],)
        ).fetchone()[0]
    assert ticket_status == "processing"
    assert svc.list_refunds("user-a")[0]["status"] == "pending_review"


def test_duplicate_decision_is_rejected_by_state_machine(isolated_db):
    """防重复审批：第二次决定被状态机以 invalid_state 拒绝。"""
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    refund = svc.list_refunds("user-a")[0]

    assert (
        svc.record_refund_decision(refund["id"], "approve", "", "ops-1")["status"]
        == "approved"
    )
    second = svc.record_refund_decision(refund["id"], "reject", "", "ops-1")
    assert second["error"] == "invalid_state"
    # 注意：图的暂停点仍在（未调用 resume）；防重复恢复由 API 层保证——
    # 第二次决定在 _resume_handoff 之前就被状态机以 409 拒绝。


def test_restart_recovery_resumes_from_persistent_checkpoint(isolated_db, tmp_path):
    """重启恢复边界：服务重启后同一 checkpoint 文件上的暂停点仍可恢复。"""
    order = _order_for()
    checkpoint = tmp_path / "checkpoints.sqlite3"

    async def scenario():
        import aiosqlite

        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        conn1 = await aiosqlite.connect(str(checkpoint))
        graph1 = create_supervisor_graph(
            _refund_llm(order["order_id"]),
            None,
            WorkingMemory(redis_url=None),
            None,
            checkpointer=AsyncSqliteSaver(conn1),
        )
        config = {"configurable": {"thread_id": "restart-1"}}
        result = await graph1.ainvoke(_initial_state("restart-1"), config=config)
        assert result.get("__interrupt__")
        await conn1.close()

        # 模拟重启：全新的图实例 + 同一份 checkpoint 文件。
        # 新实例的 LLM 调用序列从零开始，恢复后只剩合成一次调用，
        # 所以给它一个只含合成响应的独立队列。
        conn2 = await aiosqlite.connect(str(checkpoint))
        graph2 = create_supervisor_graph(
            FakeLLM([AIMessage(content="客服已批准您的退款申请，感谢耐心等待。")]),
            None,
            WorkingMemory(redis_url=None),
            None,
            checkpointer=AsyncSqliteSaver(conn2),
        )
        state = await graph2.aget_state(config)
        assert any(task.interrupts for task in state.tasks), (
            "重启后暂停点应仍在检查点中"
        )

        refund = svc.list_refunds("user-a")[0]
        svc.record_refund_decision(refund["id"], "approve", "ok", "ops-1")
        resumed = await graph2.ainvoke(
            Command(resume={"action": "approve", "note": "ok", "operator": "ops"}),
            config=config,
        )
        assert "批准" in resumed["final_response"]
        await conn2.close()

    asyncio.run(scenario())


# ---------- API 级 ----------


@pytest.fixture
def api(isolated_db, monkeypatch, tmp_path):
    from api.main import app

    from auth.database import init_database
    import tools.ticket_store as ticket_store

    # 使用隔离的账户库和会话记录，避免写入运行中的服务。
    init_database()
    monkeypatch.setattr(ticket_store, "STORE_PATH", tmp_path / "tickets.sqlite3")

    class FakeHistory:
        def __init__(self):
            self.messages = {}

        async def add_message(self, session_id, role, content, user_id=""):
            self.messages.setdefault(session_id, []).append(
                {"role": role, "content": content}
            )

        async def get_history(self, session_id, last_n=None):
            return self.messages.get(session_id, [])

    monkeypatch.setattr(api_main, "short_term_memory", FakeHistory())
    monkeypatch.setattr(api_main, "working_memory", WorkingMemory(redis_url=""))

    def fake_user(request: Request):
        return {
            "id": request.headers.get("X-Test-User", "user-a"),
            "username": request.headers.get("X-Test-Name", "tester"),
            "role": request.headers.get("X-Test-Role", "user"),
        }

    app.dependency_overrides[get_current_user] = fake_user
    yield app
    app.dependency_overrides.pop(get_current_user, None)


def test_workbench_requires_agent_role(api):
    """角色门控：工作台只属于客服；普通用户和管理员均 403。"""
    client = TestClient(api)
    assert (
        client.get(
            "/api/workbench/refunds", headers={"X-Test-Role": "user"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/workbench/refunds", headers={"X-Test-Role": "agent", "X-Test-User": "ops"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/workbench/refunds", headers={"X-Test-Role": "admin"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/workbench/tickets", headers={"X-Test-Role": "user"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/workbench/tickets", headers={"X-Test-Role": "agent", "X-Test-User": "ops"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/workbench/tickets", headers={"X-Test-Role": "admin"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/users/role",
            headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
            json={"username": "nobody", "role": "admin"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/users/role",
            headers={"X-Test-Role": "admin"},
            json={"username": "no-such-user-xyz", "role": "agent"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/admin/users/role",
            headers={"X-Test-Role": "admin"},
            json={"username": "nobody", "role": "superuser"},
        ).status_code
        == 400
    )


def test_workbench_lists_and_updates_general_handoff_tickets(api):
    from tools.ticket_store import create_or_get_ticket

    created = create_or_get_ticket(
        title="人工客服请求",
        description="用户原话：我要转人工",
        idempotency_key="user-a:handoff",
        user_id="user-a",
        session_id="session-a",
    )
    client = TestClient(api)
    headers = {"X-Test-Role": "agent", "X-Test-Name": "support"}
    response = client.get("/api/workbench/tickets", headers=headers)
    assert response.status_code == 200
    assert response.json()["tickets"][0]["ticket_id"] == created["ticket_id"]
    assert response.json()["tickets"][0]["session_id"] == "session-a"

    updated = client.post(
        f"/api/workbench/tickets/{created['ticket_id']}/status",
        headers=headers,
        json={"status": "processing"},
    )
    assert updated.status_code == 200
    assert updated.json()["ticket"]["handled_by"] == "support"

    forbidden = TestClient(api).post(
        f"/api/workbench/tickets/{created['ticket_id']}/status",
        headers={"X-Test-Role": "user"},
        json={"status": "resolved"},
    )
    assert forbidden.status_code == 403


def test_workbench_detail_exposes_handoff_payload(api):
    """详情页包含暂停线程的交接单与会话历史；未暂停时标记 thread_paused=False。"""
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    api_main.graph = graph
    refund = svc.list_refunds("user-a")[0]
    try:
        client = TestClient(api)
        body = client.get(
            f"/api/workbench/refunds/{refund['id']}", headers={"X-Test-Role": "agent", "X-Test-User": "ops"}
        ).json()
        assert body["thread_paused"] is True
        assert body["handoff"]["type"] == "refund_review"
        assert body["handoff"]["refund_id"] == refund["id"]
        assert body["refund"]["reason"] == "划痕"
    finally:
        api_main.graph = None


def test_decision_endpoint_updates_state_and_resumes_thread(api, monkeypatch):
    """决定接口：状态机落库 → 恢复线程 → 答复写入会话历史；重复决定 409。"""
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    refund = svc.list_refunds("user-a")[0]
    try:
        client = TestClient(api)
        headers = {
            "X-Test-Role": "agent",
            "X-Test-User": "ops",
            "X-Test-Name": "ops",
        }
        response = client.post(
            f"/api/workbench/refunds/{refund['id']}/decision",
            headers=headers,
            json={"action": "approve", "note": "包装完好"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["resumed"] is True
        assert "批准" in body["agent_response"]
        assert body["refund"]["status"] == "approved"
        assert body["actions"][0]["action"] == "approve"

        # 恢复产生的最终答复进入客户会话历史。
        history = asyncio.run(api_main._session_history(session_id, "user-a"))
        assert any(
            "批准" in message["content"]
            for message in history
            if message["role"] == "assistant"
        )

        # 重复决定：状态机拒绝，不再触发恢复。
        duplicate = client.post(
            f"/api/workbench/refunds/{refund['id']}/decision",
            headers=headers,
            json={"action": "reject", "note": ""},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["error"] == "invalid_state"
    finally:
        api_main.graph = None


def test_approve_executes_java_refund_when_enabled(api, monkeypatch):
    """批准后调用 Java 执行退款成功：答复里带退款单号，handoff 标记完成。"""
    from java_client.errors import JavaApiError  # noqa: F401 - 供失败用例复用

    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    monkeypatch.setenv("JAVA_EXECUTION_ENABLED", "true")

    calls = []

    async def fake_execute(refund_id, user_id):
        calls.append((refund_id, user_id))
        return {
            "executed": True,
            "message": "退款已提交",
            "java": {"refundId": 90001, "status": "REFUNDING"},
        }

    monkeypatch.setattr(api_main, "_execute_java_refund", fake_execute)

    refund = svc.list_refunds("user-a")[0]
    try:
        client = TestClient(api)
        response = client.post(
            f"/api/workbench/refunds/{refund['id']}/decision",
            headers={
                "X-Test-Role": "agent",
                "X-Test-User": "ops",
                "X-Test-Name": "ops",
            },
            json={"action": "approve", "note": "包装完好"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["resumed"] is True
        assert "退款已提交" in body["agent_response"]
        assert "90001" in body["agent_response"]
        assert body["resume_error"] == ""
        assert calls == [(refund["id"], "user-a")]
    finally:
        api_main.graph = None


def test_approve_java_failure_releases_handoff_for_retry(api, monkeypatch):
    """Java 执行失败：释放 handoff 租约，工作台可重试，不伪称成功。"""
    from java_client.errors import JavaApiError

    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    monkeypatch.setenv("JAVA_EXECUTION_ENABLED", "true")

    async def fail_execute(refund_id, user_id):
        raise JavaApiError(
            422, "BUSINESS_RULE_VIOLATION", "超过退款时效"
        )

    monkeypatch.setattr(api_main, "_execute_java_refund", fail_execute)

    refund = svc.list_refunds("user-a")[0]
    try:
        client = TestClient(api)
        response = client.post(
            f"/api/workbench/refunds/{refund['id']}/decision",
            headers={
                "X-Test-Role": "agent",
                "X-Test-User": "ops",
                "X-Test-Name": "ops",
            },
            json={"action": "approve", "note": "包装完好"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["resumed"] is False
        assert body["resume_pending"] is True
        assert "时效" in body["resume_error"]
        assert svc.get_handoff(refund["id"])["status"] == "pending"
    finally:
        api_main.graph = None


def test_decision_on_rest_created_refund_updates_without_resume(api):
    """面板直建的退款单没有图线程：决定只更新状态，resumed=False。"""
    order = _order_for()
    svc.apply_refund("user-a", order["order_id"], "划痕", "rest-key")
    refund = svc.list_refunds("user-a")[0]
    client = TestClient(api)
    response = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve", "note": "ok"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["resumed"] is False
    assert body["refund"]["status"] == "approved"


def test_cannot_approve_own_refund(api):
    """职责分离：退款发起人不能审批自己的退款（四眼原则）。"""
    order = _order_for()
    proposal = svc.create_refund_proposal(
        "user-a", order["order_id"], "划痕", "self-approval-key"
    )
    client = TestClient(api)

    own = client.post(
        f"/api/workbench/refunds/{proposal['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "user-a"},
        json={"action": "approve", "note": "自己批"},
    )
    assert own.status_code == 409
    assert own.json()["detail"]["error"] == "self_approval_forbidden"
    assert svc.get_refund_review(proposal["id"])["status"] == "pending_review"

    other = client.post(
        f"/api/workbench/refunds/{proposal['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve", "note": "客服批准"},
    )
    assert other.status_code == 200
    assert other.json()["refund"]["status"] == "approved"


def test_admin_cannot_access_workbench(api):
    """平台管理型：管理员不进入客服个案工作台，也不能审批退款。"""
    order = _order_for()
    proposal = svc.create_refund_proposal(
        "user-a", order["order_id"], "划痕", "admin-readonly-key"
    )
    client = TestClient(api)
    admin = {"X-Test-Role": "admin", "X-Test-User": "admin-1"}

    assert (
        client.get("/api/workbench/refunds", headers=admin).status_code
        == 403
    )
    blocked = client.post(
        f"/api/workbench/refunds/{proposal['id']}/decision",
        headers=admin,
        json={"action": "approve", "note": "admin"},
    )
    assert blocked.status_code == 403
    assert svc.get_refund_review(proposal["id"])["status"] == "pending_review"

    allowed = client.post(
        f"/api/workbench/refunds/{proposal['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve", "note": "agent"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["refund"]["status"] == "approved"


def test_admin_cannot_access_tickets(api):
    """平台管理型：管理员不进入客服工单队列，也不能回复或改状态。"""
    from tools.ticket_store import create_or_get_ticket

    ticket = create_or_get_ticket(
        title="只读测试",
        description="只读测试工单",
        idempotency_key="admin-ticket",
        user_id="user-a",
        session_id="session-a",
    )
    client = TestClient(api)
    admin = {"X-Test-Role": "admin", "X-Test-User": "admin-1"}

    assert (
        client.get("/api/workbench/tickets", headers=admin).status_code
        == 403
    )
    blocked = client.post(
        f"/api/workbench/tickets/{ticket['ticket_id']}/status",
        headers=admin,
        json={"status": "resolved"},
    )
    assert blocked.status_code == 403

    allowed = client.post(
        f"/api/workbench/tickets/{ticket['ticket_id']}/status",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"status": "processing"},
    )
    assert allowed.status_code == 200


def test_retry_java_execution_for_approved_proposal(api, monkeypatch):
    """页面直建提案已批准但 Java 未执行时，可以重试执行。"""
    order = _order_for()
    proposal = svc.create_refund_proposal(
        "user-a", order["order_id"], "划痕", "retry-exec-key"
    )
    svc.record_refund_decision(proposal["id"], "approve", "", "ops")
    monkeypatch.setenv("JAVA_EXECUTION_ENABLED", "true")

    calls = []

    async def fake_execute(refund_id, user_id):
        calls.append((refund_id, user_id))
        return {
            "executed": True,
            "message": "退款已提交",
            "java": {"refundId": 90003, "status": "REFUNDING"},
        }

    monkeypatch.setattr(api_main, "_execute_java_refund", fake_execute)
    client = TestClient(api)
    response = client.post(
        f"/api/workbench/refunds/{proposal['id']}/execute",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
    )

    assert response.status_code == 200
    assert response.json()["executed"] is True
    assert calls == [(proposal["id"], "user-a")]


def test_rest_created_refund_approve_executes_java_when_enabled(
    api, monkeypatch
):
    """面板直建提案批准后，没有图线程也要直接调 Java 执行。"""
    order = _order_for()
    proposal = svc.create_refund_proposal(
        "user-a", order["order_id"], "划痕", "rest-key-2"
    )
    monkeypatch.setenv("JAVA_EXECUTION_ENABLED", "true")

    calls = []

    async def fake_execute(refund_id, user_id):
        calls.append((refund_id, user_id))
        return {
            "executed": True,
            "message": "退款已提交",
            "java": {"refundId": 90002, "status": "REFUNDING"},
        }

    monkeypatch.setattr(api_main, "_execute_java_refund", fake_execute)

    client = TestClient(api)
    response = client.post(
        f"/api/workbench/refunds/{proposal['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve", "note": "ok"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["resumed"] is True
    assert "90002" in body["agent_response"]
    assert calls == [(proposal["id"], "user-a")]


def test_need_info_decision_requires_note(api):
    """要求补充信息时必须填写追问内容，否则 400。"""
    order = _order_for()
    svc.apply_refund("user-a", order["order_id"], "划痕", "info-key")
    refund = svc.list_refunds("user-a")[0]
    client = TestClient(api)
    response = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "need_info", "note": "  "},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "note_required"


def test_need_info_then_user_can_cancel(isolated_db):
    order = _order_for()
    refund = svc.apply_refund("user-a", order["order_id"], "划痕", "cancel-after-info")
    assert (
        svc.record_refund_decision(refund["id"], "need_info", "请补充信息", "operator")[
            "status"
        ]
        == "pending_review"
    )
    assert svc.cancel_refund("user-a", refund["id"])["status"] == "cancelled"


def test_first_registered_user_is_not_automatically_admin(isolated_db):
    from auth.database import create_user, init_database

    init_database()
    assert create_user("first-user", "secure-password")["role"] == "user"


def test_admin_bootstrap_requires_explicit_local_command(isolated_db, monkeypatch):
    import subprocess
    import sys
    import auth.database as database

    database.init_database()
    database.create_user("local-operator", "secure-password")
    monkeypatch.setenv("AUTH_DATABASE_PATH", str(database.DATABASE_PATH))
    result = subprocess.run(
        [sys.executable, "-m", "auth.bootstrap_admin", "local-operator"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert database.get_user_by_username("local-operator")["role"] == "admin"


def test_untrusted_tool_cannot_attach_foreign_session(api):
    """退款直调工具的双层防线：普通用户 403；授权调用者携带外来 session_id 仍被 400 拒绝。"""
    client = TestClient(api)
    arguments = {
        "name": "refund_apply",
        "arguments": {
            "order_id": "anything",
            "reason": "reason",
            "idempotency_key": "key",
            "session_id": "another-users-session",
        },
    }
    forbidden = client.post(
        "/api/tools/call", headers={"X-Test-User": "user-b"}, json=arguments
    )
    assert forbidden.status_code == 403
    response = client.post(
        "/api/tools/call",
        headers={"X-Test-User": "user-b", "X-Test-Role": "agent"},
        json=arguments,
    )
    assert response.status_code == 400


def test_rest_request_need_info_and_review_can_complete(api):
    client = TestClient(api)
    order = _order_for()
    refund = svc.apply_refund("user-a", order["order_id"], "reason", "rest-info")
    headers = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    decision_url = f"/api/workbench/refunds/{refund['id']}/decision"
    first = client.post(
        decision_url,
        headers=headers,
        json={"action": "need_info", "note": "Please describe packaging"},
    )
    assert first.status_code == 200
    assert svc.list_refunds("user-a")[0]["ticket_status"] == "processing"
    other = client.post(
        f"/api/refunds/{refund['id']}/information",
        headers={"X-Test-User": "user-b"},
        json={"content": "sealed"},
    )
    assert other.status_code == 404
    answer = client.post(
        f"/api/refunds/{refund['id']}/information", json={"content": "sealed"}
    )
    assert answer.status_code == 200
    detail = client.get(
        f"/api/workbench/refunds/{refund['id']}", headers=headers
    ).json()
    assert detail["customer_updates"][0]["content"] == "sealed"
    assert (
        client.post(
            decision_url, headers=headers, json={"action": "approve", "note": "ok"}
        ).json()["refund"]["status"]
        == "approved"
    )


def test_resume_failure_is_retryable_and_notification_is_not_duplicated(
    api, monkeypatch
):
    order = _order_for()
    real_graph, config, session_id = _pause_graph(order["order_id"])
    refund = svc.list_refunds("user-a")[0]

    class FailOnce:
        def __init__(self):
            self.failed = False

        async def aget_state(self, config):
            return await real_graph.aget_state(config)

        async def ainvoke(self, *args, **kwargs):
            if not self.failed:
                self.failed = True
                raise RuntimeError("temporary failure")
            return await real_graph.ainvoke(*args, **kwargs)

    monkeypatch.setattr(api_main, "graph", FailOnce())
    client = TestClient(api)
    headers = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    decision = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers=headers,
        json={"action": "approve", "note": "ok"},
    )
    assert decision.status_code == 200 and decision.json()["resume_pending"] is True
    assert svc.get_handoff(refund["id"])["status"] == "pending"
    url = f"/api/workbench/refunds/{refund['id']}/resume"
    assert client.post(url, headers=headers).json()["resumed"] is True
    assert client.post(url, headers=headers).json()["resumed"] is True
    messages = asyncio.run(api_main._session_history(session_id, "user-a"))
    assert sum("批准" in message["content"] for message in messages) == 1
    assert len(svc.list_refund_actions(refund["id"])) == 1


def test_cancel_resumes_the_matching_paused_session(api, monkeypatch):
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    refund = svc.list_refunds("user-a")[0]
    client = TestClient(api)
    response = client.post(f"/api/refunds/{refund['id']}/cancel")
    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    assert response.json()["resume_pending"] is False
    assert not asyncio.run(graph.aget_state(config)).next
    assert any(
        "撤回" in message["content"]
        for message in asyncio.run(api_main._session_history(session_id, "user-a"))
    )


def test_chat_does_not_replace_pending_human_checkpoint(api, monkeypatch):
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    response = TestClient(api).post(
        "/api/chat", json={"session_id": session_id, "message": "hello"}
    )
    assert response.status_code == 409
    assert asyncio.run(graph.aget_state(config)).next == ("human_review",)


def test_reusing_rest_refund_does_not_pause_an_unlinked_thread(isolated_db):
    order = _order_for()
    svc.apply_refund("user-a", order["order_id"], "划痕", "rest-first")
    graph = create_supervisor_graph(
        _refund_llm(order["order_id"]), None, WorkingMemory(redis_url=None), None
    )
    config = {"configurable": {"thread_id": "unlinked-session"}}
    result = asyncio.run(
        graph.ainvoke(_initial_state("unlinked-session"), config=config)
    )
    assert not result.get("__interrupt__")
    assert svc.list_refunds("user-a")[0]["session_id"] == ""


def test_human_question_user_reply_then_approve_resumes_original_graph(
    api, monkeypatch
):
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    refund = svc.list_refunds("user-a")[0]
    client = TestClient(api)
    staff = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    decision_url = f"/api/workbench/refunds/{refund['id']}/decision"
    ask = client.post(
        decision_url, headers=staff, json={"action": "need_info", "note": "Packaging?"}
    )
    assert ask.status_code == 200 and ask.json()["resumed"] is False
    duplicate = client.post(
        decision_url, headers=staff, json={"action": "need_info", "note": "Packaging?"}
    )
    assert duplicate.status_code == 200 and duplicate.json()["refund"]["reused"] is True
    assert len(svc.list_refund_actions(refund["id"])) == 1
    assert asyncio.run(graph.aget_state(config)).next == ("human_review",)
    assert any(
        "Packaging?" in item["content"]
        for item in asyncio.run(api_main._session_history(session_id, "user-a"))
    )
    reply = client.post(
        f"/api/refunds/{refund['id']}/information", json={"content": "Unopened"}
    )
    assert reply.status_code == 200
    approved = client.post(
        decision_url, headers=staff, json={"action": "approve", "note": "ok"}
    )
    assert approved.status_code == 200 and approved.json()["resumed"] is True
    assert not asyncio.run(graph.aget_state(config)).next


def test_foreign_legacy_session_cannot_be_read_or_approved(api):
    from auth.database import save_session_owner

    save_session_owner("other-session", "user-b")
    order = _order_for()
    refund = svc.apply_refund(
        "user-a", order["order_id"], "reason", "key", "other-session"
    )
    client = TestClient(api)
    headers = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    assert (
        client.get(
            f"/api/workbench/refunds/{refund['id']}", headers=headers
        ).status_code
        == 409
    )
    decision = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers=headers,
        json={"action": "approve"},
    )
    assert decision.status_code == 409
    assert svc.list_refunds("user-a")[0]["status"] == "pending_review"


def test_concurrent_turn_and_resume_claims_are_exclusive(isolated_db):
    assert svc.claim_session_turn("session", "one")
    assert not svc.claim_session_turn("session", "two")
    svc.release_session_turn("session", "wrong-token")
    assert not svc.claim_session_turn("session", "two")
    svc.release_session_turn("session", "one")
    assert svc.claim_session_turn("session", "two")

    order = _order_for()
    refund = svc.apply_refund("user-a", order["order_id"], "reason", "key", "session")
    svc.record_refund_decision(refund["id"], "approve", "", "operator")
    first = svc.claim_handoff(refund["id"])
    assert svc.claim_handoff(refund["id"])["error"] == "resume_in_progress"
    svc.release_handoff(first["id"], first["claimed_at"])
    assert svc.claim_handoff(refund["id"])["status"] == "running"


def test_checkpoint_completed_before_notice_can_be_retried(api, monkeypatch):
    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    original_finish = api_main.finish_handoff
    attempts = []

    def fail_once(*args):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("storage interruption")
        return original_finish(*args)

    monkeypatch.setattr(api_main, "finish_handoff", fail_once)
    refund = svc.list_refunds("user-a")[0]
    staff = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    client = TestClient(api)
    first = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers=staff,
        json={"action": "approve", "note": "ok"},
    )
    assert first.json()["resume_pending"] is True
    assert not asyncio.run(graph.aget_state(config)).next
    blocked = client.post(
        "/api/chat", json={"session_id": session_id, "message": "hello"}
    )
    assert blocked.status_code == 409
    retry = client.post(f"/api/workbench/refunds/{refund['id']}/resume", headers=staff)
    assert retry.json()["resumed"] is True
    assert len(asyncio.run(api_main._session_history(session_id, "user-a"))) == 1


def test_mismatched_refund_cannot_resume_another_paused_thread(
    api, monkeypatch, isolated_db
):
    import sqlite3

    order = _order_for()
    graph, config, session_id = _pause_graph(order["order_id"])
    monkeypatch.setattr(api_main, "graph", graph)
    original = svc.list_refunds("user-a")[0]
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "INSERT INTO orders (id, user_id, status, amount_cents, delivered_at, product) VALUES (?, ?, 'delivered', 100, ?, ?)",
            ("another-order", "user-a", order["delivered_at"], "sample"),
        )
    other = svc.apply_refund("user-a", "another-order", "reason", "other-key")
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE refund_requests SET session_id = ? WHERE id = ?",
            (session_id, other["id"]),
        )
    response = TestClient(api).post(
        f"/api/workbench/refunds/{other['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve"},
    )
    assert response.status_code == 409
    assert svc.get_refund_review(other["id"])["status"] == "pending_review"
    assert (
        asyncio.run(graph.aget_state(config)).values["pending_handoff"]["refund_id"]
        == original["id"]
    )


def test_first_registration_role_and_live_role_update(isolated_db, monkeypatch):
    from auth.database import create_user, set_user_role
    from api.main import app

    monkeypatch.setenv("JWT_SECRET_KEY", "isolated-test-secret-that-is-long-enough")
    user = create_user("staff-test", "test-password")
    assert user["role"] == "user"
    client = TestClient(app)
    assert (
        client.post(
            "/api/auth/login",
            json={"username": "staff-test", "password": "test-password"},
        ).status_code
        == 200
    )
    assert client.get("/api/workbench/refunds").status_code == 403
    set_user_role("staff-test", "agent")
    assert client.get("/api/workbench/refunds").status_code == 200


def test_persistent_checkpointer_failure_is_not_silently_downgraded(
    tmp_path, monkeypatch
):
    import agents.supervisor as supervisor

    monkeypatch.setattr(supervisor, "CHECKPOINT_PATH", tmp_path)
    monkeypatch.setattr(supervisor, "_CHECKPOINT_CONN", None)
    with pytest.raises(RuntimeError, match="Persistent checkpoint"):
        asyncio.run(supervisor.create_sqlite_checkpointer())


def test_corrupt_checkpoint_database_refuses_startup(tmp_path, monkeypatch):
    import agents.supervisor as supervisor

    checkpoint = tmp_path / "corrupt.sqlite3"
    checkpoint.write_bytes(b"not-a-sqlite-database")
    monkeypatch.setattr(supervisor, "CHECKPOINT_PATH", checkpoint)
    monkeypatch.setattr(supervisor, "_CHECKPOINT_CONN", None)
    with pytest.raises(RuntimeError, match="Persistent checkpoint"):
        asyncio.run(supervisor.create_sqlite_checkpointer())


def test_concurrent_session_claims_allow_only_one_winner(isolated_db):
    from concurrent.futures import ThreadPoolExecutor

    _order_for()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda i: svc.claim_session_turn("shared-session", f"token-{i}"),
                range(8),
            )
        )
    assert sum(results) == 1


def test_concurrent_opposing_decisions_record_only_one(isolated_db):
    from concurrent.futures import ThreadPoolExecutor

    order = _order_for()
    refund = svc.apply_refund("user-a", order["order_id"], "reason", "key")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda action: svc.record_refund_decision(
                    refund["id"], action, "", "operator"
                ),
                ("approve", "reject"),
            )
        )
    assert sum("error" not in result for result in results) == 1
    assert sum(result.get("error") == "invalid_state" for result in results) == 1
    assert len(svc.list_refund_actions(refund["id"])) == 1


def test_expired_leases_cannot_release_or_complete_new_claim(isolated_db):
    import sqlite3

    order = _order_for()
    assert svc.claim_session_turn("lease-session", "old-token")
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE session_turn_locks SET expires_at = '2000-01-01T00:00:00+00:00' WHERE session_id = ?",
            ("lease-session",),
        )
    assert svc.claim_session_turn("lease-session", "new-token")
    svc.release_session_turn("lease-session", "old-token")
    assert not svc.claim_session_turn("lease-session", "third-token")

    refund = svc.apply_refund(
        "user-a", order["order_id"], "reason", "key", "lease-session"
    )
    svc.record_refund_decision(refund["id"], "approve", "", "operator")
    first = svc.claim_handoff(refund["id"])
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE handoff_outbox SET claimed_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (first["id"],),
        )
    second = svc.claim_handoff(refund["id"])
    assert second["claimed_at"] != first["claimed_at"]
    assert not svc.finish_handoff(first["id"], first["claimed_at"], "old")
    assert svc.finish_handoff(second["id"], second["claimed_at"], "new")


def test_approved_order_cannot_start_another_refund(isolated_db):
    order = _order_for()
    first = svc.apply_refund("user-a", order["order_id"], "reason", "key-1")
    assert (
        svc.record_refund_decision(first["id"], "approve", "", "operator")["status"]
        == "approved"
    )
    assert (
        svc.apply_refund("user-a", order["order_id"], "reason", "key-2")["error"]
        == "already_approved"
    )
    assert (
        svc.apply_refund("user-a", order["order_id"], "reason", "key-1")["id"]
        == first["id"]
    )


def test_sse_chat_pause_then_staff_approval_is_visible_in_history(api, monkeypatch):
    order = _order_for()
    graph = create_supervisor_graph(
        _refund_llm(order["order_id"]), None, WorkingMemory(redis_url=""), None
    )
    monkeypatch.setattr(api_main, "graph", graph)
    client = TestClient(api)
    session_id = "sse-session"
    response = client.post(
        "/api/chat/stream", json={"session_id": session_id, "message": "申请退款"}
    )
    assert response.status_code == 200
    events = [
        json.loads(line[6:])
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    final = next(event for event in events if event.get("event") == "final")
    assert final["awaiting_human"] is True
    refund = svc.list_refunds("user-a")[0]
    review = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
        json={"action": "approve", "note": "ok"},
    )
    assert review.status_code == 200 and review.json()["resumed"] is True
    history = client.get(f"/api/history/{session_id}").json()["messages"]
    assert any(
        "批准" in message["content"]
        for message in history
        if message["role"] == "assistant"
    )


def test_staff_can_rebuild_pause_after_ticket_node_crashes(api, monkeypatch):
    from agents.ticket_handler import TicketHandlerAgent
    from auth.database import save_session_owner

    order = _order_for()
    session_id = "crashed-ticket-session"
    save_session_owner(session_id, "user-a")
    original = TicketHandlerAgent.process

    async def fail_after_creation(self, state):
        await original(self, state)
        raise RuntimeError("simulated crash before graph checkpoint")

    monkeypatch.setattr(TicketHandlerAgent, "process", fail_after_creation)
    graph = create_supervisor_graph(
        _refund_llm(order["order_id"]), None, WorkingMemory(redis_url=None), None
    )
    config = {"configurable": {"thread_id": session_id}}
    with pytest.raises(RuntimeError, match="simulated crash"):
        asyncio.run(graph.ainvoke(_initial_state(session_id), config=config))
    refund = svc.list_refunds("user-a")[0]
    assert asyncio.run(graph.aget_state(config)).next == ("ticket_handler",)
    monkeypatch.setattr(api_main, "graph", graph)
    client = TestClient(api)
    staff = {"X-Test-Role": "agent", "X-Test-User": "ops"}
    blocked = client.post(
        "/api/chat", json={"session_id": session_id, "message": "hello"}
    )
    assert blocked.status_code == 409
    prepared = client.post(
        f"/api/workbench/refunds/{refund['id']}/prepare", headers=staff
    )
    assert prepared.status_code == 200 and prepared.json()["prepared"] is True
    state = asyncio.run(graph.aget_state(config))
    assert state.next == ("human_review",)
    decision = client.post(
        f"/api/workbench/refunds/{refund['id']}/decision",
        headers=staff,
        json={"action": "approve", "note": "ok"},
    )
    assert decision.status_code == 200 and decision.json()["resumed"] is True


def test_pending_outbox_survives_restart_and_resumes_once(api, monkeypatch, tmp_path):
    import aiosqlite
    from auth.database import save_session_owner
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    order = _order_for()
    checkpoint = tmp_path / "restart-outbox.sqlite3"
    session_id = "persisted-session"
    save_session_owner(session_id, "user-a")

    async def scenario():
        conn1 = await aiosqlite.connect(str(checkpoint))
        graph1 = create_supervisor_graph(
            _refund_llm(order["order_id"]),
            None,
            WorkingMemory(redis_url=None),
            None,
            checkpointer=AsyncSqliteSaver(conn1),
        )
        config = {"configurable": {"thread_id": session_id}}
        assert (await graph1.ainvoke(_initial_state(session_id), config=config)).get(
            "__interrupt__"
        )
        refund = svc.list_refunds("user-a")[0]
        svc.record_refund_decision(refund["id"], "approve", "ok", "operator")
        monkeypatch.setattr(api_main, "graph", None)
        assert (await api_main._resume_handoff(refund["id"]))["pending"] is True
        await conn1.close()

        conn2 = await aiosqlite.connect(str(checkpoint))
        try:
            graph2 = create_supervisor_graph(
                FakeLLM([AIMessage(content="unused")]),
                None,
                WorkingMemory(redis_url=None),
                None,
                checkpointer=AsyncSqliteSaver(conn2),
            )
            monkeypatch.setattr(api_main, "graph", graph2)
            assert (await api_main._resume_handoff(refund["id"]))["resumed"] is True
            assert (await api_main._resume_handoff(refund["id"]))["resumed"] is True
            assert len(await api_main._session_history(session_id, "user-a")) == 1
            assert len(svc.list_refund_actions(refund["id"])) == 1
        finally:
            await conn2.close()

    asyncio.run(scenario())


def test_login_and_register_responses_include_role(isolated_db, monkeypatch):
    """登录/注册响应必须带 role——否则前端登录后看不到客服工作台入口。"""
    from auth.database import init_database, set_user_role

    monkeypatch.setenv("AUTH_DATABASE_PATH", str(isolated_db.parent / "app.db"))
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-for-role-payload-check")
    import importlib

    from auth import database as auth_db

    importlib.reload(auth_db)
    auth_db.init_database()
    auth_db.create_user("role_check_user", "Secret#123")
    set_user_role("role_check_user", "agent")

    monkeypatch.setenv("AUTH_DATABASE_PATH", str(isolated_db.parent / "app.db"))
    importlib.reload(auth_db)
    api_main_reloaded = importlib.reload(api_main)
    client = TestClient(api_main_reloaded.app)

    login = client.post(
        "/api/auth/login",
        json={"username": "role_check_user", "password": "Secret#123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "agent", "登录响应必须包含实时角色"

    reg = client.post(
        "/api/auth/register",
        json={"username": "role_check_new", "password": "Secret#123"},
    )
    assert reg.status_code in (200, 201)
    assert reg.json()["user"]["role"] == "user"


def test_admin_account_crud_api(api):
    """账号管理：新增（手机号预置）→ 列表显示手机号 → 编辑 → 删除。"""
    client = TestClient(api)
    admin = {"X-Test-Role": "admin", "X-Test-User": "admin-1"}

    created = client.post(
        "/api/admin/users",
        headers=admin,
        json={"phone": "13700001111", "username": "新客服", "role": "agent"},
    )
    assert created.status_code == 201, created.text
    user = created.json()["user"]
    assert user["phone"] == "13700001111"
    assert user["role"] == "agent"
    assert user["source"] == "provisioned"

    listed = client.get("/api/admin/users", headers=admin).json()["users"]
    assert any(item["id"] == user["id"] and item["phone"] == "13700001111" for item in listed)

    updated = client.patch(
        f"/api/admin/users/{user['id']}",
        headers=admin,
        json={"username": "改名客服", "role": "user"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["user"]["username"] == "改名客服"
    assert updated.json()["user"]["role"] == "user"

    deleted = client.delete(f"/api/admin/users/{user['id']}", headers=admin)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["soft"] is False
    assert client.get("/api/admin/users", headers=admin).json()["users"] == []


def test_admin_delete_unified_account_is_soft(api):
    """统一登录账号删除改为停用，保留订单/退款/审计数据。"""
    import auth.database as auth_db

    user = auth_db.upsert_external_user("dianjian:777", "统一用户", "13700002222")
    client = TestClient(api)
    admin = {"X-Test-Role": "admin", "X-Test-User": "admin-1"}

    deleted = client.delete(f"/api/admin/users/{user['id']}", headers=admin)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["soft"] is True
    row = auth_db.get_user_by_id(user["id"])
    assert row is not None and row["disabled"] == 1


def test_workbench_internal_knowledge_search_is_agent_only(api, monkeypatch):
    """F2b：客服工作台内部知识搜索，只允许 agent，固定查 internal。"""
    from knowledge.service import KnowledgeHit

    class FakeKnowledge:
        backend = "remote"

        def __init__(self):
            self.calls = []

        async def search(self, query, top_k=5, min_score=0.5):
            self.calls.append(
                {"query": query, "top_k": top_k, "min_score": min_score}
            )
            return [
                KnowledgeHit(
                    doc_id="internal-1",
                    source="POL-INTERNAL-COMP-001.md",
                    content="单笔赔付 500 元以下可由一线客服批准。",
                    score=0.91,
                )
            ]

    fake = FakeKnowledge()
    monkeypatch.setattr(
        api_main, "get_knowledge_service", lambda visibility=None: fake
    )
    client = TestClient(api)
    agent = {"X-Test-Role": "agent", "X-Test-User": "ops"}

    response = client.post(
        "/api/workbench/knowledge/search",
        headers=agent,
        json={"query": "赔付上限", "top_k": 3},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["visibility"] == "internal"
    assert body["results"][0]["source"] == "POL-INTERNAL-COMP-001.md"
    assert fake.calls == [{"query": "赔付上限", "top_k": 3, "min_score": 0.5}]

    forbidden = client.post(
        "/api/workbench/knowledge/search",
        headers={"X-Test-Role": "user"},
        json={"query": "赔付上限"},
    )
    assert forbidden.status_code == 403

    empty = client.post(
        "/api/workbench/knowledge/search",
        headers=agent,
        json={"query": "   "},
    )
    assert empty.status_code == 400


def test_admin_knowledge_management_proxies_to_rag(api, monkeypatch):
    """F3：管理员知识库列表/上传/删除/重建索引；普通用户 403。"""
    class FakeAdminClient:
        def __init__(self):
            self.uploads = []
            self.deleted = []
            self.reindexed = []

        async def list_documents(self, visibility="", page=1, page_size=50):
            return {
                "items": [
                    {
                        "id": 1,
                        "filename": "POL-TEST.md",
                        "visibility": visibility or "public",
                        "doc_type": "policy",
                        "version": "v1",
                        "status": "ready",
                        "chunk_count": 3,
                    }
                ],
                "total": 1,
                "page": page,
                "page_size": page_size,
            }

        async def upload_document(self, **kwargs):
            self.uploads.append(kwargs)
            return {
                "id": 2,
                "filename": kwargs["filename"],
                "visibility": kwargs["visibility"],
                "status": "pending",
            }

        async def delete_document(self, document_id):
            self.deleted.append(document_id)
            return {"deleted": True, "documentId": document_id}

        async def reindex_document(self, document_id):
            self.reindexed.append(document_id)
            return {"id": document_id, "status": "ready"}

    fake = FakeAdminClient()
    monkeypatch.setattr(
        api_main, "get_knowledge_admin_client", lambda: fake
    )
    client = TestClient(api)
    admin = {"X-Test-Role": "admin", "X-Test-User": "admin-1"}

    listed = client.get(
        "/api/admin/knowledge/documents?visibility=public", headers=admin
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["filename"] == "POL-TEST.md"

    uploaded = client.post(
        "/api/admin/knowledge/documents",
        headers=admin,
        files={"file": ("new-policy.md", b"# new policy", "text/markdown")},
        data={
            "visibility": "internal",
            "doc_type": "policy",
            "version": "v2",
            "is_active": "true",
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    assert fake.uploads[0]["visibility"] == "internal"
    assert fake.uploads[0]["version"] == "v2"
    assert fake.uploads[0]["content"] == b"# new policy"

    deleted = client.delete(
        "/api/admin/knowledge/documents/2", headers=admin
    )
    assert deleted.status_code == 200
    assert fake.deleted == [2]

    reindexed = client.post(
        "/api/admin/knowledge/documents/2/reindex", headers=admin
    )
    assert reindexed.status_code == 200
    assert fake.reindexed == [2]

    forbidden = client.get(
        "/api/admin/knowledge/documents",
        headers={"X-Test-Role": "user"},
    )
    assert forbidden.status_code == 403


def test_image_attachments_are_scoped_to_owner_and_agent(api):
    """F4b：图片按会话归属保存；客户只能看自己的，客服可看。"""
    from auth.database import save_session_owner
    from storage.after_sales import get_chat_attachment, save_chat_attachment

    save_session_owner("session-image", "user-a")
    png = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAusB9Wl2nXQAAAAASUVORK5CYII="
    )
    attachment = save_chat_attachment("session-image", "user-a", png)
    assert get_chat_attachment(attachment["id"])["mime"] == "image/png"

    client = TestClient(api)
    owner = {"X-Test-Role": "user", "X-Test-User": "user-a"}
    other = {"X-Test-Role": "user", "X-Test-User": "user-b"}
    agent = {"X-Test-Role": "agent", "X-Test-User": "ops"}

    history = client.get("/api/history/session-image", headers=owner)
    assert history.status_code == 200
    assert history.json()["attachments"][0]["id"] == attachment["id"]

    assert client.get(
        f"/api/attachments/{attachment['id']}", headers=owner
    ).status_code == 200
    assert client.get(
        f"/api/attachments/{attachment['id']}", headers=other
    ).status_code == 403
    assert client.get(
        f"/api/attachments/{attachment['id']}", headers=agent
    ).status_code == 200


def test_workbench_refund_detail_includes_session_images(api):
    """F4b：客服打开退款详情时能看到该会话上传的客户图片。"""
    from auth.database import save_session_owner
    from storage.after_sales import save_chat_attachment

    save_session_owner("session-image-wb", "user-a")
    png = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAusB9Wl2nXQAAAAASUVORK5CYII="
    )
    attachment = save_chat_attachment("session-image-wb", "user-a", png)
    order = _order_for()
    proposal = svc.create_refund_proposal(
        "user-a",
        order["order_id"],
        "商品破损，附图片",
        "wb-image-key",
        session_id="session-image-wb",
    )
    client = TestClient(api)
    response = client.get(
        f"/api/workbench/refunds/{proposal['id']}",
        headers={"X-Test-Role": "agent", "X-Test-User": "ops"},
    )
    assert response.status_code == 200, response.text
    attachments = response.json()["attachments"]
    assert [item["id"] for item in attachments] == [attachment["id"]]
