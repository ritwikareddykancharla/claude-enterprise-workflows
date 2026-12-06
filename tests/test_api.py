"""FastAPI REST, PyJWT Auth (REQUIRE_AUTH=1), Multi-PDF Upload (pypdf), Resumable SSE Checkpoints & Lambda Tests."""

from __future__ import annotations

import json
import os
from typing import List
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

os.environ["DISABLE_LIVE_LLM"] = "1"

from backend.app.main import app
from backend.app.providers import AnthropicProvider, BedrockProvider
from backend.lambda_handler import lambda_handler

client = TestClient(app)


def _make_minimal_pdf_bytes(text: str) -> bytes:
    """Build a valid single-page PDF byte stream readable by pypdf.PdfReader."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 750 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def _parse_sse_events(raw_sse: str) -> List[dict]:
    events = []
    for block in raw_sse.strip().split("\n\n"):
        if not block.strip():
            continue
        data_lines = [line[len("data: ") :] for line in block.splitlines() if line.startswith("data: ")]
        if data_lines:
            events.append(json.loads("\n".join(data_lines)))
    return events


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "anthropic" in body["providers"]
    assert "bedrock" in body["providers"]
    assert "us.anthropic.claude-haiku-4-5-20251001-v1:0" in body["providers"]["bedrock"]
    assert body["packets_loaded"] >= 4


def test_pyjwt_auth_and_require_auth_enforcement(monkeypatch):
    # /api/auth/me always requires valid Bearer JWT
    assert client.get("/api/auth/me").status_code == 401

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

    # When REQUIRE_AUTH=1, missing or invalid tokens MUST be rejected with 401 on protected routes
    monkeypatch.setenv("REQUIRE_AUTH", "1")
    assert client.post("/api/jobs", json={"packet_id": "pkt-finops-msa-01"}).status_code == 401
    assert (
        client.post(
            "/api/jobs",
            json={"packet_id": "pkt-finops-msa-01"},
            headers={"Authorization": "Bearer invalid.jwt.token"},
        ).status_code
        == 401
    )
    ok_resp = client.post(
        "/api/jobs",
        json={"packet_id": "pkt-finops-msa-01"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert ok_resp.status_code == 201


def test_multi_pdf_upload_pypdf_extraction_and_validation():
    pdf_msa = _make_minimal_pdf_bytes(
        "SECTION 4.2 SECURITY INCIDENT REPORTING: Vendor shall notify Client within 72 hours of any breach."
    )
    pdf_dpa = _make_minimal_pdf_bytes(
        "ARTICLE 3.1 BREACH NOTIFICATION SLA: Processor shall notify Controller within 24 hours of a breach."
    )
    pdf_sop = _make_minimal_pdf_bytes(
        "RUNBOOK STEP 1.2 FAILOVER TARGET: SREs maintain a Recovery Time Objective (RTO) of 15 minutes."
    )

    # Uploading only 1 PDF must fail validation (requires 2-5 PDFs)
    bad = client.post(
        "/api/jobs/upload",
        files=[("files", ("vendor_msa.pdf", pdf_msa, "application/pdf"))],
    )
    assert bad.status_code == 400
    assert "between 2 and 5" in bad.json()["detail"]

    # Uploading 3 valid PDFs parses via pypdf with deterministic character offsets
    resp = client.post(
        "/api/jobs/upload",
        files=[
            ("files", ("vendor_msa.pdf", pdf_msa, "application/pdf")),
            ("files", ("data_addendum_dpa.pdf", pdf_dpa, "application/pdf")),
            ("files", ("dr_runbook_sop.pdf", pdf_sop, "application/pdf")),
        ],
        data={"title": "Uploaded 3-PDF Compliance Packet", "provider": "bedrock"},
    )
    assert resp.status_code == 201
    job = resp.json()
    assert job["document_count"] == 3
    assert len(job["documents"]) == 3
    for doc in job["documents"]:
        assert doc["page_count"] == 1
        assert doc["char_count"] == len(doc["text"])
        assert doc["char_count"] > 20
    # Ingesting step is immediately checkpointed
    assert [cp["step_name"] for cp in job["checkpoints"]] == ["ingesting"]

    # Stream the uploaded PDF job and verify cross-document contradiction (72h vs 24h) + verbatim citation
    with client.stream("GET", f"/jobs/{job['job_id']}/stream?step_delay_ms=0") as sse_resp:
        assert sse_resp.status_code == 200
        events = _parse_sse_events("".join(sse_resp.iter_text()))

    assert [e["step"] for e in events] == ["ingesting", "extracting", "verifying", "complete"]
    # `ingesting` was already checkpointed at upload time -> replayed=True!
    assert events[0]["replayed"] is True
    assert events[1]["replayed"] is False
    complete_ev = events[-1]
    assert len(complete_ev["contradictions"]) == 1
    assert complete_ev["verification"]["citation_accuracy_pct"] == 100.0


def test_resumable_sse_replays_job_checkpoints_without_reinvoking_claude():
    create_resp = client.post(
        "/api/jobs",
        json={"packet_id": "pkt-finops-msa-01", "provider": "bedrock", "enable_prompt_caching": True},
    )
    assert create_resp.status_code == 201
    job_id = create_resp.json()["job_id"]

    # First stream executes all 4 steps and calls provider synthesis exactly ONCE
    orig_synth = BedrockProvider.synthesize_packet_brief
    call_counter = {"count": 0}

    def _counting_synth(self, *args, **kwargs):
        call_counter["count"] += 1
        return orig_synth(self, *args, **kwargs)

    with patch.object(BedrockProvider, "synthesize_packet_brief", new=_counting_synth):
        with client.stream("GET", f"/jobs/{job_id}/stream?step_delay_ms=0") as resp1:
            assert resp1.status_code == 200
            assert "text/event-stream" in resp1.headers["content-type"]
            events1 = _parse_sse_events("".join(resp1.iter_text()))

        assert [e["step"] for e in events1] == ["ingesting", "extracting", "verifying", "complete"]
        assert all(e["replayed"] is False for e in events1)
        assert call_counter["count"] == 1

    # Browser refresh / reconnect on BOTH `/jobs/{job_id}/stream` and `/api/jobs/{job_id}/stream`
    # MUST replay all 4 steps from `job_checkpoints` with ZERO Claude API calls!
    with patch.object(
        BedrockProvider,
        "synthesize_packet_brief",
        side_effect=AssertionError("Claude provider MUST NOT be re-invoked on checkpoint replay!"),
    ) as spy_replay:
        with client.stream("GET", f"/jobs/{job_id}/stream?step_delay_ms=0") as resp2:
            assert resp2.status_code == 200
            events2 = _parse_sse_events("".join(resp2.iter_text()))

        with client.stream("GET", f"/api/jobs/{job_id}/stream?step_delay_ms=0") as resp3:
            assert resp3.status_code == 200
            events3 = _parse_sse_events("".join(resp3.iter_text()))

        assert spy_replay.call_count == 0
        for ev_list in (events2, events3):
            assert [e["step"] for e in ev_list] == ["ingesting", "extracting", "verifying", "complete"]
            assert all(e["replayed"] is True for e in ev_list)
            assert all(e["claude_calls"] == 0 for e in ev_list)
            assert all(e["billed_cost_usd"] == 0.0 for e in ev_list)


def test_demo_token_and_packets_crud():
    demo = client.post("/api/auth/demo-token")
    assert demo.status_code == 200
    token = demo.json()["access_token"]

    pkts = client.get("/api/packets")
    assert pkts.status_code == 200
    assert len(pkts.json()) >= 4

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


def test_aws_lambda_function_url_handler_and_checkpoint_replay():
    r_health = lambda_handler({"requestContext": {"http": {"method": "GET", "path": "/api/health"}}})
    assert r_health["statusCode"] == 200
    assert json.loads(r_health["body"])["status"] == "ok"

    r_tok = lambda_handler({"requestContext": {"http": {"method": "POST", "path": "/api/auth/demo-token"}}})
    assert r_tok["statusCode"] == 200
    assert "access_token" in json.loads(r_tok["body"])

    r_job = lambda_handler(
        {
            "requestContext": {"http": {"method": "POST", "path": "/api/jobs"}},
            "body": json.dumps({"packet_id": "pkt-finops-msa-01", "provider": "bedrock"}),
        }
    )
    assert r_job["statusCode"] == 201
    jid = json.loads(r_job["body"])["job_id"]

    # First stream populates SQLite job_checkpoints
    r_s1 = lambda_handler({"requestContext": {"http": {"method": "GET", "path": f"/api/jobs/{jid}/stream"}}})
    assert r_s1["statusCode"] == 200
    evs1 = _parse_sse_events(r_s1["body"])
    assert [e["step"] for e in evs1] == ["ingesting", "extracting", "verifying", "complete"]
    assert all(e["replayed"] is False for e in evs1)

    # Second stream replays from job_checkpoints with zero Claude calls
    r_s2 = lambda_handler({"requestContext": {"http": {"method": "GET", "path": f"/api/jobs/{jid}/stream"}}})
    assert r_s2["statusCode"] == 200
    evs2 = _parse_sse_events(r_s2["body"])
    assert all(e["replayed"] is True and e["claude_calls"] == 0 for e in evs2)
