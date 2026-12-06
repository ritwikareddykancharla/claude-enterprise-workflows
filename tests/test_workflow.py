"""Workflow engine, provider abstraction, MCP schema & 25-packet regression tests."""

from __future__ import annotations

import os
import tempfile
import pytest

os.environ["DISABLE_LIVE_LLM"] = "1"

from backend.app.db import DatabaseStore
from backend.app.mcp_server import MCPDocumentServer, MCP_TOOL_DEFINITIONS, validate_tool_arguments
from backend.app.models import WorkflowRunRequest
from backend.app.providers import (
    AnthropicProvider,
    BedrockProvider,
    CircuitBreaker,
    CircuitBreakerOpenError,
    ThrottleError,
    execute_with_retry,
)
from backend.app.workflow import MultiDocumentWorkflowEngine
from benchmarks.run_benchmark import generate_25_enterprise_packets


_BENCH_PACKETS = generate_25_enterprise_packets()


def test_provider_tool_schemas_are_identical_across_anthropic_and_bedrock():
    anth = AnthropicProvider()
    bed = BedrockProvider()
    anth_tools = anth.build_tool_schemas()
    bed_tools = bed.build_tool_schemas()

    assert len(anth_tools) == len(bed_tools) == len(MCP_TOOL_DEFINITIONS) == 5
    for a, b, canonical in zip(anth_tools, bed_tools, MCP_TOOL_DEFINITIONS):
        assert a["name"] == canonical["name"]
        assert b["toolSpec"]["name"] == canonical["name"]
        assert a["input_schema"] == canonical["inputSchema"]
        assert b["toolSpec"]["inputSchema"]["json"] == canonical["inputSchema"]


def test_prompt_caching_headers_and_warm_cache_hit():
    anth = AnthropicProvider(model="claude-sonnet-4-5")
    hdr_on, label_on = anth.build_cache_headers(True)
    assert hdr_on["cache_control"] == {"type": "ephemeral"}
    assert "ephemeral" in label_on

    bed = BedrockProvider(model="anthropic.claude-3-5-sonnet-20241022-v2:0")
    bhdr, blabel = bed.build_cache_headers(True)
    assert bhdr["cachePoint"] == {"type": "default"}
    assert "cachePoint" in blabel

    r1 = anth.synthesize_packet_brief(
        packet_id="pkt-cache-test",
        packet_title="Cache Test Packet",
        corpus_text="Sample enterprise corpus " * 200,
        obligations=[],
        contradictions=[],
        enable_prompt_caching=True,
    )
    r2 = anth.synthesize_packet_brief(
        packet_id="pkt-cache-test",
        packet_title="Cache Test Packet",
        corpus_text="Sample enterprise corpus " * 200,
        obligations=[],
        contradictions=[],
        enable_prompt_caching=True,
    )
    assert r1.cache_hit is False
    assert r1.cache_creation_input_tokens > 0
    assert r2.cache_hit is True
    assert r2.cache_read_input_tokens > 0
    assert r2.estimated_cost_usd < r1.estimated_cost_usd


def test_exponential_backoff_and_circuit_breaker_on_429_529():
    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=10.0)
    sleeps = []
    attempts = {"count": 0}

    def flaky_call():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise ThrottleError(429, "Rate limit exceeded")
        return "recovered-ok"

    result, retries = execute_with_retry(
        flaky_call, breaker, max_retries=3, base_delay_s=0.01, sleep_fn=sleeps.append
    )
    assert result == "recovered-ok"
    assert retries == 2
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]
    assert breaker.state == "closed"

    # Now trip the circuit breaker on repeated 529 errors
    def always_overloaded():
        raise ThrottleError(529, "Anthropic overloaded")

    with pytest.raises(ThrottleError):
        execute_with_retry(
            always_overloaded, breaker, max_retries=4, base_delay_s=0.001, sleep_fn=lambda _: None
        )
    assert breaker.state == "open"
    with pytest.raises(CircuitBreakerOpenError):
        breaker.before_call()


def test_mcp_tool_schema_validation_rejects_invalid_args():
    ok, err = validate_tool_arguments("mcp_list_packet_documents", {"packet_id": "pkt-1"})
    assert ok is True and err is None

    ok_bad, err_bad = validate_tool_arguments("mcp_list_packet_documents", {"packet_id": 123})
    assert ok_bad is False and "string" in (err_bad or "")

    ok_extra, err_extra = validate_tool_arguments(
        "mcp_list_packet_documents", {"packet_id": "pkt-1", "unexpected": True}
    )
    assert ok_extra is False and "Unexpected" in (err_extra or "")

    ok_missing, err_missing = validate_tool_arguments("mcp_verify_span_citation", {"packet_id": "pkt-1"})
    assert ok_missing is False and "Missing required" in (err_missing or "")


def test_strict_verification_rejects_ungrounded_hallucination_probe():
    with tempfile.TemporaryDirectory() as tmp:
        store = DatabaseStore(database_url=f"sqlite:///{tmp}/verify.db")
        engine = MultiDocumentWorkflowEngine(store=store)
        res = engine.run_workflow(
            WorkflowRunRequest(
                packet_id="pkt-finops-msa-01",
                provider="anthropic",
                enable_prompt_caching=True,
                inject_ungrounded_probe=True,
            ),
            persist=True,
        )
        assert res.verification.rejected_ungrounded_claims == 1
        assert res.verification.rejected_details[0].claim_id == "OBL-HALLUCINATED-999"
        assert all(ob.obligation_id != "OBL-HALLUCINATED-999" for ob in res.obligations)
        assert all(ob.verified for ob in res.obligations)
        assert len(res.contradictions) >= 3
        assert res.verification.citation_accuracy_pct == 100.0


@pytest.mark.parametrize(
    "packet,ground_truth",
    _BENCH_PACKETS,
    ids=[pkt.packet_id for pkt, _ in _BENCH_PACKETS],
)
def test_25_packet_deterministic_prompt_and_schema_regression(packet, ground_truth):
    """25 deterministic prompt, span-citation, contradiction & MCP schema regression checks."""
    with tempfile.TemporaryDirectory() as tmp:
        store = DatabaseStore(database_url=f"sqlite:///{tmp}/reg.db")
        store.save_packet(packet)
        engine = MultiDocumentWorkflowEngine(store=store)

        provider = "anthropic" if int(packet.packet_id.split("-")[-1]) % 2 == 1 else "bedrock"
        res = engine.run_workflow(
            WorkflowRunRequest(
                packet_id=packet.packet_id,
                provider=provider,
                enable_prompt_caching=True,
                inject_ungrounded_probe=ground_truth["inject_ungrounded_probe"],
            ),
            persist=False,
        )

        # 1. All 4 typed stages present in strict order
        assert [s.stage for s in res.stages] == ["retrieval", "synthesis", "verification", "output"]

        # 2. All MCP tool calls passed strict JSON Schema validation
        assert len(res.mcp_tool_calls) > 0
        assert all(tc.schema_valid for tc in res.mcp_tool_calls)

        # 3. Exact expected cross-document contradictions detected
        assert len(res.contradictions) == ground_truth["expected_contradictions"]

        # 4. Every emitted obligation & contradiction has verbatim verified spans
        assert len(res.obligations) == ground_truth["expected_obligations"]
        assert res.verification.citation_accuracy_pct == 100.0
        mcp = MCPDocumentServer({packet.packet_id: packet})
        for ob in res.obligations:
            v = mcp.call_tool(
                "mcp_verify_span_citation",
                {
                    "packet_id": packet.packet_id,
                    "doc_id": ob.citation.doc_id,
                    "span_start": ob.citation.span_start,
                    "span_end": ob.citation.span_end,
                    "quote": ob.citation.quote,
                },
            )
            assert v["ok"] and v["result"]["verified"] is True

        # 5. Ungrounded hallucination probe rejected if injected
        expected_rejected = 1 if ground_truth["inject_ungrounded_probe"] else 0
        assert res.verification.rejected_ungrounded_claims == expected_rejected
