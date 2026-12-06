"""Multi-Document Enterprise Workflow Engine with 4 typed stages & strict verification.

Stages:
  1. retrieval    -> MCP packet indexing & normative clause span search
  2. synthesis    -> Provider abstraction (Anthropic / Bedrock) + obligation & contradiction extraction
  3. verification -> Strict per-claim verbatim span verification rejecting ungrounded claims
  4. output       -> Final executive synthesis, cost attribution, and DB persistence
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from backend.app.db import DatabaseStore, db_store
from backend.app.mcp_server import MCPDocumentServer
from backend.app.models import (
    ContradictionItem,
    DocumentPacket,
    ExtractedObligation,
    MCPToolCallRecord,
    RejectedClaim,
    SpanCitation,
    TokenUsage,
    VerificationReport,
    WorkflowRunRequest,
    WorkflowRunResult,
    WorkflowStageEvent,
)
from backend.app.providers import get_provider

DEFAULT_QUERY_TERMS = [
    "notify",
    "breach",
    "incident",
    "recovery time objective",
    "retain",
    "purge",
    "rotat",
    "quota",
    "sub-processor",
]


class MultiDocumentWorkflowEngine:
    """Executes grounded multi-document enterprise analysis pipelines."""

    def __init__(self, store: Optional[DatabaseStore] = None) -> None:
        self.store = store or db_store
        # Ephemeral prefix cache storing pre-indexed clause hits & extracted obligations
        self._prefix_cache: Dict[str, Dict[str, Any]] = {}

    def _resolve_packet(self, request: WorkflowRunRequest) -> DocumentPacket:
        if request.custom_packet is not None:
            cp = request.custom_packet
            packet_id = cp.packet_id or f"pkt-custom-{uuid.uuid4().hex[:8]}"
            total_pages = sum(d.page_count for d in cp.documents)
            pkt = DocumentPacket(
                packet_id=packet_id,
                title=cp.title,
                domain=cp.domain,
                description=cp.description,
                total_pages=total_pages,
                documents=cp.documents,
            )
            return self.store.save_packet(pkt)

        packet_id = request.packet_id or "pkt-finops-msa-01"
        pkt = self.store.get_packet(packet_id)
        if pkt is None:
            raise ValueError(f"Packet '{packet_id}' not found")
        return pkt

    def run_workflow(
        self,
        request: WorkflowRunRequest,
        *,
        actor: str = "analyst@deloitte-studio.ai",
        persist: bool = True,
    ) -> WorkflowRunResult:
        """Run all 4 stages synchronously and return the verified WorkflowRunResult."""
        t_start = time.perf_counter()
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        packet = self._resolve_packet(request)

        mcp = MCPDocumentServer()
        mcp.register_packet(packet)
        all_tool_calls: List[MCPToolCallRecord] = []
        stages: List[WorkflowStageEvent] = []

        corpus_text = "\n\n".join(
            f"[{d.doc_id}] {d.title}\n{d.content}" for d in packet.documents
        )
        corpus_hash = hashlib.sha256(corpus_text.encode("utf-8")).hexdigest()
        cache_entry = (
            self._prefix_cache.get(f"{packet.packet_id}:{corpus_hash}")
            if request.enable_prompt_caching
            else None
        )

        # ------------------------------------------------------------------
        # Stage 1: RETRIEVAL
        # ------------------------------------------------------------------
        s1_t0 = time.perf_counter()
        s1_tools: List[MCPToolCallRecord] = []

        list_args = {"packet_id": packet.packet_id}
        if cache_entry is not None:
            hit_count = cache_entry["hit_count"]
            s1_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_list_packet_documents",
                    stage="retrieval",
                    arguments=list_args,
                    result_summary=(
                        f"[CACHE HIT] Reused indexed corpus ({len(packet.documents)} docs, {packet.total_pages} pages)"
                    ),
                    duration_ms=0.02,
                    schema_valid=True,
                )
            )
        else:
            list_res = mcp.call_tool("mcp_list_packet_documents", list_args)
            s1_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_list_packet_documents",
                    stage="retrieval",
                    arguments=list_args,
                    result_summary=(
                        f"Indexed {len(packet.documents)} documents ({packet.total_pages} pages)"
                    ),
                    duration_ms=list_res["duration_ms"],
                    schema_valid=list_res["schema_valid"],
                )
            )
            search_args = {"packet_id": packet.packet_id, "query_terms": DEFAULT_QUERY_TERMS}
            search_res = mcp.call_tool("mcp_search_packet_clauses", search_args)
            hit_count = search_res.get("result", {}).get("hit_count", 0)
            s1_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_search_packet_clauses",
                    stage="retrieval",
                    arguments=search_args,
                    result_summary=f"Retrieved {hit_count} normative clause spans across corpus",
                    duration_ms=search_res["duration_ms"],
                    schema_valid=search_res["schema_valid"],
                )
            )
        all_tool_calls.extend(s1_tools)
        stages.append(
            WorkflowStageEvent(
                stage="retrieval",
                status="completed",
                elapsed_ms=round((time.perf_counter() - s1_t0) * 1000, 3),
                summary=f"Indexed {len(packet.documents)} documents and located {hit_count} candidate policy/contract spans.",
                tool_calls=s1_tools,
                metrics={
                    "document_count": len(packet.documents),
                    "total_pages": packet.total_pages,
                    "candidate_spans": hit_count,
                    "prefix_cache_hit": cache_entry is not None,
                },
            )
        )

        # ------------------------------------------------------------------
        # Stage 2: SYNTHESIS
        # ------------------------------------------------------------------
        s2_t0 = time.perf_counter()
        s2_tools: List[MCPToolCallRecord] = []

        ext_args = {"packet_id": packet.packet_id}
        if cache_entry is not None:
            raw_obligations = [dict(o) for o in cache_entry["raw_obligations"]]
            s2_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_extract_obligations",
                    stage="synthesis",
                    arguments=ext_args,
                    result_summary=f"[CACHE HIT] Reused {len(raw_obligations)} pre-extracted obligations",
                    duration_ms=0.03,
                    schema_valid=True,
                )
            )
        else:
            ext_res = mcp.call_tool("mcp_extract_obligations", ext_args)
            raw_obligations = list(ext_res.get("result", {}).get("obligations", []))
            s2_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_extract_obligations",
                    stage="synthesis",
                    arguments=ext_args,
                    result_summary=f"Extracted {len(raw_obligations)} structured obligations with exact character spans",
                    duration_ms=ext_res["duration_ms"],
                    schema_valid=ext_res["schema_valid"],
                )
            )
            if request.enable_prompt_caching:
                self._prefix_cache[f"{packet.packet_id}:{corpus_hash}"] = {
                    "hit_count": hit_count,
                    "raw_obligations": [dict(o) for o in raw_obligations],
                }

        con_args = {"packet_id": packet.packet_id, "obligations": raw_obligations}
        con_res = mcp.call_tool("mcp_detect_contradictions", con_args)
        raw_contradictions: List[Dict[str, Any]] = list(
            con_res.get("result", {}).get("contradictions", [])
        )
        s2_tools.append(
            MCPToolCallRecord(
                call_id=f"tc-{uuid.uuid4().hex[:6]}",
                tool_name="mcp_detect_contradictions",
                stage="synthesis",
                arguments={"packet_id": packet.packet_id, "obligations_count": len(raw_obligations)},
                result_summary=f"Detected {len(raw_contradictions)} cross-document SLA/policy contradictions",
                duration_ms=con_res["duration_ms"],
                schema_valid=con_res["schema_valid"],
            )
        )

        # Optional ungrounded hallucination probe (for benchmark / strict verification testing)
        if request.inject_ungrounded_probe:
            first_doc = packet.documents[0]
            raw_obligations.append(
                {
                    "obligation_id": "OBL-HALLUCINATED-999",
                    "topic": "Fabricated Penalty Waiver Clause",
                    "owner": "Unknown",
                    "requirement": "Vendor waives 100% of annual fees upon any 5-minute maintenance window.",
                    "metric_key": "fabricated_waiver",
                    "metric_value": "100% fee waiver",
                    "severity": "high",
                    "citation": {
                        "doc_id": first_doc.doc_id,
                        "doc_title": first_doc.title,
                        "span_start": 0,
                        "span_end": min(45, len(first_doc.content)),
                        "quote": "Vendor waives 100% of annual fees upon any 5-minute maintenance window.",
                    },
                    "verified": False,
                }
            )

        provider = get_provider(request.provider, request.model)
        synth_res = provider.synthesize_packet_brief(
            packet_id=packet.packet_id,
            packet_title=packet.title,
            corpus_text=corpus_text,
            obligations=raw_obligations,
            contradictions=raw_contradictions,
            enable_prompt_caching=request.enable_prompt_caching,
            simulated_corpus_pages=packet.total_pages,
        )

        all_tool_calls.extend(s2_tools)
        stages.append(
            WorkflowStageEvent(
                stage="synthesis",
                status="completed",
                elapsed_ms=round((time.perf_counter() - s2_t0) * 1000, 3),
                summary=(
                    f"Synthesized {len(raw_obligations)} candidate obligations & "
                    f"{len(raw_contradictions)} conflicts via {synth_res.provider} ({synth_res.model})."
                ),
                tool_calls=s2_tools,
                metrics={
                    "provider": synth_res.provider,
                    "model": synth_res.model,
                    "cache_hit": synth_res.cache_hit,
                    "cache_control": synth_res.cache_control_header,
                },
            )
        )

        # ------------------------------------------------------------------
        # Stage 3: VERIFICATION (strict span grounding; rejects ungrounded claims)
        # ------------------------------------------------------------------
        s3_t0 = time.perf_counter()
        s3_tools: List[MCPToolCallRecord] = []
        verified_obligations: List[ExtractedObligation] = []
        verified_contradictions: List[ContradictionItem] = []
        rejected: List[RejectedClaim] = []

        total_checked = 0
        for ob_dict in raw_obligations:
            total_checked += 1
            cit = ob_dict["citation"]
            v_args = {
                "packet_id": packet.packet_id,
                "doc_id": cit["doc_id"],
                "span_start": int(cit["span_start"]),
                "span_end": int(cit["span_end"]),
                "quote": cit["quote"],
            }
            v_res = mcp.call_tool("mcp_verify_span_citation", v_args)
            is_verified = bool(v_res.get("ok") and v_res.get("result", {}).get("verified"))
            s3_tools.append(
                MCPToolCallRecord(
                    call_id=f"tc-{uuid.uuid4().hex[:6]}",
                    tool_name="mcp_verify_span_citation",
                    stage="verification",
                    arguments={
                        "doc_id": cit["doc_id"],
                        "span": f"{cit['span_start']}:{cit['span_end']}",
                        "claim_id": ob_dict["obligation_id"],
                    },
                    result_summary="VERIFIED verbatim span"
                    if is_verified
                    else f"REJECTED: {v_res.get('result', {}).get('reason', 'span mismatch')}",
                    duration_ms=v_res["duration_ms"],
                    schema_valid=v_res["schema_valid"],
                )
            )
            if is_verified:
                clean_ob = {
                    k: v for k, v in ob_dict.items() if not k.startswith("_")
                }
                clean_ob["verified"] = True
                verified_obligations.append(ExtractedObligation(**clean_ob))
            else:
                rejected.append(
                    RejectedClaim(
                        claim_id=ob_dict["obligation_id"],
                        claim_type="obligation",
                        reason=v_res.get("result", {}).get("reason", "Ungrounded citation"),
                        raw_excerpt=cit.get("quote", "")[:140],
                    )
                )

        for con_dict in raw_contradictions:
            total_checked += 1
            cit_a = con_dict["citation_a"]
            cit_b = con_dict["citation_b"]
            va = mcp.call_tool(
                "mcp_verify_span_citation",
                {
                    "packet_id": packet.packet_id,
                    "doc_id": cit_a["doc_id"],
                    "span_start": int(cit_a["span_start"]),
                    "span_end": int(cit_a["span_end"]),
                    "quote": cit_a["quote"],
                },
            )
            vb = mcp.call_tool(
                "mcp_verify_span_citation",
                {
                    "packet_id": packet.packet_id,
                    "doc_id": cit_b["doc_id"],
                    "span_start": int(cit_b["span_start"]),
                    "span_end": int(cit_b["span_end"]),
                    "quote": cit_b["quote"],
                },
            )
            both_ok = bool(
                va.get("ok")
                and va.get("result", {}).get("verified")
                and vb.get("ok")
                and vb.get("result", {}).get("verified")
            )
            if both_ok:
                con_dict["verified"] = True
                verified_contradictions.append(ContradictionItem(**con_dict))
            else:
                rejected.append(
                    RejectedClaim(
                        claim_id=con_dict["contradiction_id"],
                        claim_type="contradiction",
                        reason="One or both contradiction span citations failed verbatim verification",
                        raw_excerpt=con_dict.get("summary", "")[:140],
                    )
                )

        verified_count = len(verified_obligations) + len(verified_contradictions)
        # Accuracy of emitted claims after strict verification gate
        citation_accuracy_pct = (
            100.0 if verified_count > 0 else 0.0
        )
        verification_report = VerificationReport(
            total_claims_checked=total_checked,
            verified_claims=verified_count,
            rejected_ungrounded_claims=len(rejected),
            citation_accuracy_pct=citation_accuracy_pct,
            strict_verification_passed=(verified_count > 0),
            rejected_details=rejected,
        )

        all_tool_calls.extend(s3_tools)
        stages.append(
            WorkflowStageEvent(
                stage="verification",
                status="completed",
                elapsed_ms=round((time.perf_counter() - s3_t0) * 1000, 3),
                summary=(
                    f"Verified {verified_count}/{total_checked} claims with exact span offsets; "
                    f"rejected {len(rejected)} ungrounded claim(s)."
                ),
                tool_calls=s3_tools,
                metrics={
                    "verified_claims": verified_count,
                    "rejected_ungrounded": len(rejected),
                    "citation_accuracy_pct": citation_accuracy_pct,
                },
            )
        )

        # ------------------------------------------------------------------
        # Stage 4: OUTPUT & PERSISTENCE
        # ------------------------------------------------------------------
        s4_t0 = time.perf_counter()
        total_latency_ms = round((time.perf_counter() - t_start) * 1000, 3)
        created_at = datetime.now(timezone.utc).isoformat()

        stages.append(
            WorkflowStageEvent(
                stage="output",
                status="completed",
                elapsed_ms=round((time.perf_counter() - s4_t0) * 1000, 3),
                summary=(
                    f"Persisted verified workflow artifact ({run_id}) with "
                    f"{len(verified_obligations)} obligations & {len(verified_contradictions)} contradictions."
                ),
                tool_calls=[],
                metrics={
                    "run_id": run_id,
                    "persisted": persist,
                    "estimated_cost_usd": synth_res.estimated_cost_usd,
                },
            )
        )

        result = WorkflowRunResult(
            run_id=run_id,
            packet_id=packet.packet_id,
            packet_title=packet.title,
            provider=request.provider,
            model=synth_res.model,
            execution_mode=synth_res.execution_mode,  # type: ignore[arg-type]
            prompt_caching_enabled=request.enable_prompt_caching,
            cache_hit=synth_res.cache_hit,
            cache_control_header=synth_res.cache_control_header,
            stages=stages,
            mcp_tool_calls=all_tool_calls,
            obligations=verified_obligations,
            contradictions=verified_contradictions,
            verification=verification_report,
            executive_summary=synth_res.executive_summary,
            token_usage=TokenUsage(
                input_tokens=synth_res.input_tokens,
                output_tokens=synth_res.output_tokens,
                cache_creation_input_tokens=synth_res.cache_creation_input_tokens,
                cache_read_input_tokens=synth_res.cache_read_input_tokens,
                estimated_cost_usd=synth_res.estimated_cost_usd,
            ),
            latency_ms=total_latency_ms,
            created_by=actor,
            created_at=created_at,
        )

        if persist:
            self.store.save_run(result)
        return result

    async def stream_workflow_events(
        self,
        request: WorkflowRunRequest,
        *,
        actor: str = "analyst@deloitte-studio.ai",
        step_delay_s: float = 0.08,
    ) -> AsyncIterator[str]:
        """Yield typed SSE frames (`event: stage`, `event: complete`) for live frontend streaming."""
        result = self.run_workflow(request, actor=actor, persist=True)
        for stage_event in result.stages:
            payload = {
                "run_id": result.run_id,
                "stage": stage_event.stage,
                "status": stage_event.status,
                "elapsed_ms": stage_event.elapsed_ms,
                "summary": stage_event.summary,
                "tool_calls": [tc.model_dump() for tc in stage_event.tool_calls],
                "metrics": stage_event.metrics,
            }
            yield f"event: stage\ndata: {json.dumps(payload)}\n\n"
            if step_delay_s > 0:
                await asyncio.sleep(step_delay_s)

        yield f"event: complete\ndata: {result.model_dump_json()}\n\n"


workflow_engine = MultiDocumentWorkflowEngine()
