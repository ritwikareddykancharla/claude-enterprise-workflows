"""FastAPI REST, JWT Auth, SSE streaming, MCP JSON-RPC & AWS Lambda handler tests."""

from __future__ import annotations

import json
import os
from fastapi.testclient import TestClient

os.environ["DISABLE_LIVE_LLM"] = "1"

from backend.app.main import app
from backend.lambda_handler import lambda_handler

client = TestClient(app)


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "anthropic" in body["providers"]
    assert "bedrock" in body["providers"]
    assert body["packets_loaded"] >= 4


def test_jwt_auth_login_and_me():
    # Missing token returns 401
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    # Valid credentials return HS256 JWT
    tok_resp = client.post(
        "/api/auth/token",
        json={"email": "analyst@deloitte-studio.ai", "password": "studio-demo-password"},
    )
    assert tok_resp.status_code == 200
    token = tok_resp.json()["access_token"]
    assert token.count(".") == 2

    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["authenticated"] is True
    assert me_resp.json()["user"]["sub"] == "analyst@deloitte-studio.ai"


def test_demo_token_and_packets_crud():
    demo = client.post("/api/auth/demo-token")
    assert demo.status_code == 200
    token = demo.json()["access_token"]

    pkts = client.get("/api/packets")
    assert pkts.status_code == 200
    assert len(pkts.json()) >= 4

    # Create a custom packet via API
    created = client.post(
        "/api/packets",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "API Test Custom Packet",
            "domain": "Security Engineering",
            "description": "Custom packet created in pytest",
            "documents": [
                {
                    "doc_id": "custom-doc-1",
                    "title": "Custom MSA",
                    "doc_type": "MSA",
                    "page_count": 6,
                    "content": "Vendor shall notify Client within 48 hours of any security incident.",
                },
                {
                    "doc_id": "custom-doc-2",
                    "title": "Custom SOP",
                    "doc_type": "SOP",
                    "page_count": 4,
                    "content": "Operations must notify Client within 12 hours of any security incident.",
                },
            ],
        },
    )
    assert created.status_code == 201
    pkt_id = created.json()["packet_id"]

    run_resp = client.post(
        "/api/workflows/run",
        headers={"Authorization": f"Bearer {token}"},
        json={"packet_id": pkt_id, "provider": "bedrock", "enable_prompt_caching": True},
    )
    assert run_resp.status_code == 200
    run_body = run_resp.json()
    assert run_body["provider"] == "bedrock"
    assert len(run_body["contradictions"]) == 1
    assert run_body["verification"]["citation_accuracy_pct"] == 100.0


def test_sse_workflow_streaming_endpoint():
    with client.stream(
        "POST",
        "/api/workflows/stream?step_delay_ms=0",
        json={
            "packet_id": "pkt-finops-msa-01",
            "provider": "anthropic",
            "enable_prompt_caching": True,
        },
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        raw = "".join(resp.iter_text())

    assert "event: stage" in raw
    assert "event: complete" in raw
    for stage_name in ("retrieval", "synthesis", "verification", "output"):
        assert f'"stage": "{stage_name}"' in raw


def test_mcp_jsonrpc_and_benchmark_endpoints():
    tools_resp = client.get("/api/mcp/tools")
    assert tools_resp.status_code == 200
    assert len(tools_resp.json()["tools"]) == 5

    rpc_resp = client.post(
        "/api/mcp/rpc",
        json={
            "jsonrpc": "2.0",
            "id": "req-1",
            "method": "tools/call",
            "params": {
                "name": "mcp_list_packet_documents",
                "arguments": {"packet_id": "pkt-finops-msa-01"},
            },
        },
    )
    assert rpc_resp.status_code == 200
    assert len(rpc_resp.json()["result"]["documents"]) == 3

    bench_resp = client.get("/api/benchmark")
    assert bench_resp.status_code == 200
    assert bench_resp.json()["packet_count"] == 25
    assert bench_resp.json()["summary"]["schema_validation_pass_rate_pct"] == 100.0


def test_aws_lambda_function_url_handler():
    r_health = lambda_handler({"requestContext": {"http": {"method": "GET", "path": "/api/health"}}})
    assert r_health["statusCode"] == 200
    assert json.loads(r_health["body"])["status"] == "ok"

    r_tok = lambda_handler({"requestContext": {"http": {"method": "POST", "path": "/api/auth/demo-token"}}})
    assert r_tok["statusCode"] == 200
    assert "access_token" in json.loads(r_tok["body"])

    r_bench = lambda_handler({"requestContext": {"http": {"method": "GET", "path": "/api/benchmark"}}})
    assert r_bench["statusCode"] == 200
    assert json.loads(r_bench["body"])["packet_count"] == 25

    r_run = lambda_handler(
        {
            "requestContext": {"http": {"method": "POST", "path": "/api/workflows/run"}},
            "body": json.dumps(
                {
                    "packet_id": "pkt-finops-msa-01",
                    "provider": "bedrock",
                    "enable_prompt_caching": True,
                }
            ),
        }
    )
    assert r_run["statusCode"] == 200
    run_data = json.loads(r_run["body"])
    assert len(run_data["contradictions"]) >= 3
    assert run_data["verification"]["citation_accuracy_pct"] == 100.0
