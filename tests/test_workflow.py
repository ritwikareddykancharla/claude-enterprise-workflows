"""Workflow engine, provider caching payloads, tenacity retry, verbatim verifier & 25-packet regression tests."""

from __future__ import annotations

import os
import tempfile

import pytest

os.environ["DISABLE_LIVE_LLM"] = "1"

from backend.app.db import DatabaseStore
from backend.app.mcp_server import MCPDocumentServer, MCP_TOOL_DEFINITIONS, validate_tool_arguments
from backend.app.models import VerifiedCitation, WorkflowRunRequest
from backend.app.providers import (
    AnthropicProvider,
    BedrockProvider,
    CircuitBreaker,
    CircuitBreakerOpenError,
    ThrottleError,
    execute_with_retry,
)
from backend.app.verifier import verify_citation, verify_workflow_claims
from backend.app.workflow import MultiDocumentWorkflowEngine
from benchmarks.run_benchmark import generate_25_enterprise_packets


_BENCH_PACKETS = generate_25_enterprise_packets()


def test_provider_tool_schemas_and_prompt_caching_payloads():
    anth = AnthropicProvider(model="claude-haiku-4-5-20251001")
    bed = BedrockProvider(model="us.anthropic.claude-haiku-4-5-20251001-v1:0")
    anth_tools = anth.build_tool_schemas()
    bed_tools = bed.build_tool_schemas()

    assert len(anth_tools) == len(bed_tools) == len(MCP_TOOL_DEFINITIONS) == 5
    for a, b, canonical in zip(anth_tools, bed_tools, MCP_TOOL_DEFINITIONS):
        assert a["name"] == canonical["name"]
        assert b["toolSpec"]["name"] == canonical["name"]
        assert a["input_schema"] == canonical["inputSchema"]
        assert b["toolSpec"]["inputSchema"]["json"] == canonical["inputSchema"]

    # Verify exact Anthropic `cache_control: {"type": "ephemeral"}` block
    anth_payload = anth.build_request_payload(
        system_prompt="System",
        shared_document_context="Shared contract text",
        user_prompt="Extract obligations",
        enable_prompt_caching=True,
    )
    assert anth_payload["system"][1]["cache_control"] == {"type": "ephemeral"}

    # Verify exact Bedrock Converse `{"cachePoint": {"type": "default"}}` block right after doc text
    bed_payload = bed.build_request_payload(
        system_prompt="System",
        shared_document_context="Shared contract text",
        user_prompt="Extract obligations",
        enable_prompt_caching=True,
    )
    assert bed_payload["system"][1] == {"cachePoint": {"type": "default"}}


def test_tenacity_exponential_backoff_and_circuit_breaker_on_429_529():
    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=10.0)
    sleeps = []
    attempts = {"count": 0}

    def flaky_call():
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise ThrottleError(429, "Rate limit exceeded")
        if attempts["count"] == 2:
            raise ThrottleError(529, "Anthropic overloaded")
        return "recovered-ok"

    result, retries = execute_with_retry(
        flaky_call, breaker, max_retries=3, base_delay_s=0.01, sleep_fn=sleeps.append
    )
    assert result == "recovered-ok"
    assert retries == 2
    assert len(sleeps) == 2
    assert breaker.state == "closed"

    # Repeated 529 errors trip the circuit breaker
    def always_overloaded():
        raise ThrottleError(529, "ServiceUnavailableException")

    with pytest.raises(ThrottleError):
        execute_with_retry(
            always_overloaded, breaker, max_retries=4, base_delay_s=0.001, sleep_fn=lambda _: None
        )
    assert breaker.state == "open"
    with pytest.raises(CircuitBreakerOpenError):
        breaker.before_call()


def test_verbatim_citation_verifier_enforces_exact_offsets_and_rejects_hallucinations():
    docs = {
        "doc-msa": (
            "SECTION 4.2 SECURITY INCIDENT REPORTING: Vendor shall notify Client within 72 hours of a breach."
        ),
        "doc-dpa": (
            "ARTICLE 3.1 BREACH NOTIFICATION SLA: Processor shall notify Controller within 24 hours of a breach."
        ),
    }

    # Exact verbatim quote aligns cleanly to exact (start_char, end_char)
    ok = verify_citation(
        {
            "doc_id": "doc-msa",
            "start_char": 0,
            "end_char": 10,
            "quote": "Vendor shall notify Client within 72 hours of a breach.",
        },
        docs,
        align_offsets=True,
    )
    assert ok.verified is True
    assert isinstance(ok.citation, VerifiedCitation)
    assert docs["doc-msa"][ok.citation.start_char : ok.citation.end_char] == ok.citation.quote

    # Fabricated quote fails verbatim verification
    bad = verify_citation(
        {
            "doc_id": "doc-msa",
            "start_char": 0,
            "end_char": 40,
            "quote": "Vendor waives 100% of fees upon any 5-minute outage.",
        },
        docs,
        align_offsets=True,
    )
    assert bad.verified is False
    assert bad.citation is None

    # Unknown doc_id rejected
    unknown = verify_citation(
        {"doc_id": "doc-nonexistent", "start_char": 0, "end_char": 10, "quote": "Vendor shall"},
        docs,
        align_offsets=True,
    )
    assert unknown.verified is False

    # End-to-end claim batch verifier keeps valid & rejects fabricated claim
    obs, cons, report = verify_workflow_claims(
        docs,
        [
            {
                "obligation_id": "OBL-1",
                "topic": "Breach Notice",
                "citation": {
                    "doc_id": "doc-msa",
                    "start_char": 0,
                    "end_char": 1,
                    "quote": "Vendor shall notify Client within 72 hours of a breach.",
                },
            },
            {
                "obligation_id": "OBL-HALLUCINATED-999",
                "topic": "Fake Waiver",
                "citation": {
                    "doc_id": "doc-msa",
                    "start_char": 0,
                    "end_char": 20,
                    "quote": "Vendor waives all fees.",
                },
            },
        ],
        [],
    )
    assert len(obs) == 1
    assert report.rejected_ungrounded_claims == 1
    assert report.citation_accuracy_pct == 100.0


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
                provider="bedrock",
                enable_prompt_caching=True,
                inject_ungrounded_probe=True,
            ),
            persist=True,
        )
        assert res.verification.rejected_ungrounded_claims == 1
        assert res.verification.rejected_details[0].claim_id == "OBL-HALLUCINATED-999"
        assert all(ob.obligation_id != "OBL-HALLUCINATED-999" for ob in res.obligations)
        assert all(ob.verified and ob.verified_citation is not None for ob in res.obligations)
        assert len(res.contradictions) >= 3
        assert res.verification.citation_accuracy_pct == 100.0


@pytest.mark.parametrize(
    "packet,ground_truth",
    _BENCH_PACKETS,
    ids=[pkt.packet_id for pkt, _ in _BENCH_PACKETS],
)
def test_25_packet_schema_contradiction_and_citation_regression(packet, ground_truth):
    """25-packet regression checks for schema compliance, contradiction recall & verbatim citation verification."""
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

        # 3. Exact expected cross-document contradictions detected (100% recall)
        assert len(res.contradictions) == ground_truth["expected_contradictions"]
        detected_keys = {c.metric_key for c in res.contradictions}
        assert detected_keys == set(ground_truth["expected_contradiction_keys"])

        # 4. Every emitted obligation & contradiction has exact verbatim VerifiedCitation offsets
        assert len(res.obligations) == ground_truth["expected_obligations"]
        assert res.verification.citation_accuracy_pct == 100.0
        docs_by_id = {d.doc_id: d.content for d in packet.documents}
        for ob in res.obligations:
            assert ob.verified_citation is not None
            vc = ob.verified_citation
            assert docs_by_id[vc.doc_id][vc.start_char : vc.end_char] == vc.quote

        for con in res.contradictions:
            assert con.verified_citation_a is not None and con.verified_citation_b is not None
            va, vb = con.verified_citation_a, con.verified_citation_b
            assert docs_by_id[va.doc_id][va.start_char : va.end_char] == va.quote
            assert docs_by_id[vb.doc_id][vb.start_char : vb.end_char] == vb.quote

        # 5. Ungrounded hallucination probe rejected when injected
        expected_rejected = 1 if ground_truth["inject_ungrounded_probe"] else 0
        assert res.verification.rejected_ungrounded_claims == expected_rejected
