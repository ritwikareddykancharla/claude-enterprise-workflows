"""Multi-Document Enterprise Workflow Engine with Postgres Checkpoints, Resumable SSE & Strict Verifier.

Supports:
1. Checkpointed Job Pipeline (`ingesting` -> `extracting` -> `verifying` -> `complete`)
   persisted to `job_checkpoints(job_id, step_name, payload, created_at)` so browser reloads
   or reconnects to `GET /jobs/{job_id}/stream` replay already-checkpointed steps directly
   from the DB (`replayed: true`, zero Claude API calls).
2. Classic 4-stage MCP Workflow (`retrieval` -> `synthesis` -> `verification` -> `output`)
   for `/api/workflows/run` and `/api/workflows/stream`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional

from backend.app.config import active_provider_name
from backend.app.db import DatabaseStore, db_store
from backend.app.mcp_server import MCPDocumentServer
from backend.app.models import (
    ContradictionItem,
    DocumentPacket,
    ExtractedObligation,
    JobCheckpointRecord,
    JobCreateRequest,
    JobResponse,
    MCPToolCallRecord,
    ParsedDocument,
    TokenUsage,
    WorkflowRunRequest,
    WorkflowRunResult,
    WorkflowStageEvent,
)
from backend.app.pdf_parser import packet_to_parsed_documents, parsed_documents_to_packet
from backend.app.providers import get_provider
from backend.app.verifier import verify_workflow_claims

JOB_STEP_ORDER = ("ingesting", "extracting", "verifying", "complete")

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
    """Executes grounded multi-document enterprise analysis pipelines with DB checkpoints."""

    def __init__(self, store: Optional[DatabaseStore] = None) -> None:
        self.store = store or db_store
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

    # ------------------------------------------------------------------
    # Checkpointed Jobs (`POST /api/jobs`, `POST /api/jobs/upload`, `GET /jobs/{id}/stream`)
    # ------------------------------------------------------------------
    def create_job_from_request(
        self,
        request: JobCreateRequest,
        *,
        actor: str = "analyst@deloitte-studio.ai",
    ) -> JobResponse:
        provider_name = (request.provider or active_provider_name()).lower()
        provider = get_provider(provider_name, request.model)
        job_id = f"job-{uuid.uuid4().hex[:10]}"

        if request.documents:
            docs = request.documents
            packet_id = request.packet_id or f"pkt-{job_id}"
            title = request.title or f"Multi-Document Audit ({len(docs)} documents)"
            pkt = parsed_documents_to_packet(packet_id, title, docs)
            self.store.save_packet(pkt)
        else:
            packet_id = request.packet_id or "pkt-finops-msa-01"
            pkt = self.store.get_packet(packet_id)
            if pkt is None:
                raise ValueError(f"Packet '{packet_id}' not found")
            docs = packet_to_parsed_documents(pkt)
            title = request.title or pkt.title

        job = self.store.create_job(
            job_id=job_id,
            packet_id=packet_id,
            title=title,
            provider=provider.provider_name,
            model=provider.model,
            enable_prompt_caching=request.enable_prompt_caching,
            inject_ungrounded_probe=request.inject_ungrounded_probe,
            documents=docs,
            created_by=actor,
            status="queued",
        )
        return self._to_job_response(job)

    def create_job_from_parsed_pdfs(
        self,
        docs: List[ParsedDocument],
        *,
        title: Optional[str] = None,
        provider_name: Optional[str] = None,
        model: Optional[str] = None,
        enable_prompt_caching: bool = True,
        actor: str = "analyst@deloitte-studio.ai",
    ) -> JobResponse:
        resolved_provider = (provider_name or active_provider_name()).lower()
        provider = get_provider(resolved_provider, model)
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        packet_id = f"pkt-pdf-{job_id}"
        job_title = title or f"Uploaded PDF Packet ({len(docs)} PDFs)"

        pkt = parsed_documents_to_packet(packet_id, job_title, docs)
        self.store.save_packet(pkt)

        job = self.store.create_job(
            job_id=job_id,
            packet_id=packet_id,
            title=job_title,
            provider=provider.provider_name,
            model=provider.model,
            enable_prompt_caching=enable_prompt_caching,
            inject_ungrounded_probe=False,
            documents=docs,
            created_by=actor,
            status="ingesting",
        )
        # Persist the `ingesting` checkpoint immediately after pypdf parsing
        self.store.save_checkpoint(
            job_id,
            "ingesting",
            {
                "step": "ingesting",
                "status": "completed",
                "packet_id": packet_id,
                "document_count": len(docs),
                "total_pages": sum(d.page_count for d in docs),
                "total_chars": sum(d.char_count for d in docs),
                "documents": [
                    {
                        "doc_id": d.doc_id,
                        "filename": d.filename,
                        "title": d.title,
                        "doc_type": d.doc_type,
                        "page_count": d.page_count,
                        "char_count": d.char_count,
                    }
                    for d in docs
                ],
                "summary": f"Parsed {len(docs)} PDFs ({sum(d.page_count for d in docs)} pages, {sum(d.char_count for d in docs):,} chars) with deterministic character offsets.",
            },
        )
        return self._to_job_response(job)

    def get_job_response(self, job_id: str) -> Optional[JobResponse]:
        job = self.store.get_job(job_id)
        if not job:
            return None
        return self._to_job_response(job)

    def _to_job_response(self, job: Dict[str, Any]) -> JobResponse:
        checkpoints_map = self.store.get_checkpoints(job["job_id"])
        ordered_cps: List[JobCheckpointRecord] = [
            checkpoints_map[step] for step in JOB_STEP_ORDER if step in checkpoints_map
        ]
        return JobResponse(
            job_id=job["job_id"],
            packet_id=job["packet_id"],
            title=job["title"],
            provider=job["provider"],
            model=job["model"],
            enable_prompt_caching=job["enable_prompt_caching"],
            status=job["status"],
            document_count=len(job["documents"]),
            documents=job["documents"],
            checkpoints=ordered_cps,
            stream_url=f"/jobs/{job['job_id']}/stream",
            api_stream_url=f"/api/jobs/{job['job_id']}/stream",
            created_by=job["created_by"],
            created_at=job["created_at"],
        )

    def _execute_job_step(
        self,
        job: Dict[str, Any],
        step_name: str,
        checkpoints: Dict[str, JobCheckpointRecord],
    ) -> Dict[str, Any]:
        """Execute a single uncompleted step for a job and return its checkpoint payload."""
        t0 = time.perf_counter()
        docs: List[ParsedDocument] = job["documents"]
        pkt = parsed_documents_to_packet(job["packet_id"], job["title"], docs)
        mcp = MCPDocumentServer()
        mcp.register_packet(pkt)

        if step_name == "ingesting":
            payload = {
                "step": "ingesting",
                "status": "completed",
                "packet_id": pkt.packet_id,
                "document_count": len(docs),
                "total_pages": sum(d.page_count for d in docs),
                "total_chars": sum(d.char_count for d in docs),
                "documents": [
                    {
                        "doc_id": d.doc_id,
                        "filename": d.filename,
                        "title": d.title,
                        "doc_type": d.doc_type,
                        "page_count": d.page_count,
                        "char_count": d.char_count,
                    }
                    for d in docs
                ],
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "claude_calls": 0,
                "summary": f"Ingested {len(docs)} documents ({sum(d.page_count for d in docs)} pages, {sum(d.char_count for d in docs):,} chars) with deterministic char offsets.",
            }
            return payload

        if step_name == "extracting":
            ext_res = mcp.call_tool("mcp_extract_obligations", {"packet_id": pkt.packet_id})
            raw_obligations = list(ext_res.get("result", {}).get("obligations", []))
            con_res = mcp.call_tool(
                "mcp_detect_contradictions",
                {"packet_id": pkt.packet_id, "obligations": raw_obligations},
            )
            raw_contradictions = list(con_res.get("result", {}).get("contradictions", []))

            if job.get("inject_ungrounded_probe") and docs:
                first_doc = docs[0]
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
                            "span_end": min(45, len(first_doc.text)),
                            "quote": "Vendor waives 100% of annual fees upon any 5-minute maintenance window.",
                        },
                        "verified": False,
                    }
                )

            corpus_text = "\n\n".join(f"[{d.doc_id}] {d.title}\n{d.text}" for d in docs)
            provider = get_provider(job["provider"], job["model"])
            synth = provider.synthesize_packet_brief(
                packet_id=pkt.packet_id,
                packet_title=pkt.title,
                corpus_text=corpus_text,
                obligations=raw_obligations,
                contradictions=raw_contradictions,
                enable_prompt_caching=job["enable_prompt_caching"],
                simulated_corpus_pages=pkt.total_pages,
            )

            return {
                "step": "extracting",
                "status": "completed",
                "provider": synth.provider,
                "model": synth.model,
                "execution_mode": synth.execution_mode,
                "prompt_caching_enabled": job["enable_prompt_caching"],
                "cache_hit": synth.cache_hit,
                "cache_control_header": synth.cache_control_header,
                "raw_obligations": [
                    {k: v for k, v in o.items() if not k.startswith("_")}
                    for o in raw_obligations
                ],
                "raw_contradictions": raw_contradictions,
                "executive_summary": synth.executive_summary,
                "token_usage": {
                    "input_tokens": synth.input_tokens,
                    "output_tokens": synth.output_tokens,
                    "cache_creation_input_tokens": synth.cache_creation_input_tokens,
                    "cache_read_input_tokens": synth.cache_read_input_tokens,
                    "estimated_cost_usd": synth.estimated_cost_usd,
                },
                "claude_calls": 1,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "summary": (
                    f"Extracted {len(raw_obligations)} candidate obligations & "
                    f"{len(raw_contradictions)} cross-document contradictions via {synth.provider} ({synth.model})."
                ),
            }

        if step_name == "verifying":
            extract_payload = checkpoints["extracting"].payload
            raw_obs = extract_payload.get("raw_obligations", [])
            raw_cons = extract_payload.get("raw_contradictions", [])
            verified_obs, verified_cons, report = verify_workflow_claims(
                docs, raw_obs, raw_cons, align_offsets=True
            )
            return {
                "step": "verifying",
                "status": "completed",
                "obligations": [o.model_dump() for o in verified_obs],
                "contradictions": [c.model_dump() for c in verified_cons],
                "verification": report.model_dump(),
                "claude_calls": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "summary": (
                    f"Verified {report.verified_claims}/{report.total_claims_checked} claims verbatim "
                    f"against exact (doc_id, start_char, end_char) slices; rejected {report.rejected_ungrounded_claims}."
                ),
            }

        # step_name == "complete"
        extract_payload = checkpoints["extracting"].payload
        verify_payload = checkpoints["verifying"].payload
        return {
            "step": "complete",
            "status": "completed",
            "job_id": job["job_id"],
            "packet_id": job["packet_id"],
            "title": job["title"],
            "provider": extract_payload.get("provider", job["provider"]),
            "model": extract_payload.get("model", job["model"]),
            "execution_mode": extract_payload.get("execution_mode", "deterministic_grounded"),
            "prompt_caching_enabled": job["enable_prompt_caching"],
            "cache_hit": extract_payload.get("cache_hit", False),
            "cache_control_header": extract_payload.get("cache_control_header", "disabled"),
            "executive_summary": extract_payload.get("executive_summary", ""),
            "token_usage": extract_payload.get("token_usage", {}),
            "obligations": verify_payload.get("obligations", []),
            "contradictions": verify_payload.get("contradictions", []),
            "verification": verify_payload.get("verification", {}),
            "documents": [d.model_dump() for d in docs],
            "claude_calls": 0,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "summary": (
                f"Job {job['job_id']} complete and checkpointed to DB "
                f"({len(verify_payload.get('obligations', []))} verified obligations, "
                f"{len(verify_payload.get('contradictions', []))} conflicts)."
            ),
        }

    async def stream_job_events(
        self,
        job_id: str,
        *,
        step_delay_s: float = 0.05,
    ) -> AsyncIterator[str]:
        """Stream typed SSE `event: step` frames, replaying persisted `job_checkpoints` with zero Claude calls."""
        job = self.store.get_job(job_id)
        if job is None:
            raise ValueError(f"Job '{job_id}' not found")

        checkpoints = self.store.get_checkpoints(job_id)

        for step_name in JOB_STEP_ORDER:
            if step_name in checkpoints:
                cp = checkpoints[step_name]
                event_payload = {
                    **cp.payload,
                    "job_id": job_id,
                    "step": step_name,
                    "replayed": True,
                    "checkpointed_at": cp.created_at,
                    "claude_calls": 0,
                    "billed_cost_usd": 0.0,
                }
            else:
                self.store.update_job_status(job_id, step_name)
                payload = self._execute_job_step(job, step_name, checkpoints)
                cp = self.store.save_checkpoint(job_id, step_name, payload)
                checkpoints[step_name] = cp
                event_payload = {
                    **payload,
                    "job_id": job_id,
                    "step": step_name,
                    "replayed": False,
                    "checkpointed_at": cp.created_at,
                    "billed_cost_usd": float(
                        payload.get("token_usage", {}).get("estimated_cost_usd", 0.0)
                    )
                    if step_name == "extracting"
                    else 0.0,
                }
                if step_name == "complete":
                    self.store.update_job_status(job_id, "complete")

            yield f"event: step\ndata: {json.dumps(event_payload)}\n\n"
            if step_delay_s > 0:
                await asyncio.sleep(step_delay_s)

    # ------------------------------------------------------------------
    # Synchronous 4-stage MCP Workflow Engine (`/api/workflows/run`)
    # ------------------------------------------------------------------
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

        # Stage 1: RETRIEVAL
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
                    result_summary=f"[CACHE HIT] Reused indexed corpus ({len(packet.documents)} docs, {packet.total_pages} pages)",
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
                    result_summary=f"Indexed {len(packet.documents)} documents ({packet.total_pages} pages)",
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

        # Stage 2: SYNTHESIS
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

        # Stage 3: VERIFICATION via Verbatim Citation Verifier + MCP audit records
        s3_t0 = time.perf_counter()
        s3_tools: List[MCPToolCallRecord] = []
        docs_by_id = {d.doc_id: d.content for d in packet.documents}
        doc_titles = {d.doc_id: d.title for d in packet.documents}
        verified_obligations, verified_contradictions, verification_report = verify_workflow_claims(
            docs_by_id,
            raw_obligations,
            raw_contradictions,
            doc_titles=doc_titles,
            align_offsets=False,
        )

        for ob_dict in raw_obligations:
            cit = ob_dict["citation"]
            v_res = mcp.call_tool(
                "mcp_verify_span_citation",
                {
                    "packet_id": packet.packet_id,
                    "doc_id": cit["doc_id"],
                    "span_start": int(cit["span_start"]),
                    "span_end": int(cit["span_end"]),
                    "quote": cit["quote"],
                },
            )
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

        all_tool_calls.extend(s3_tools)
        stages.append(
            WorkflowStageEvent(
                stage="verification",
                status="completed",
                elapsed_ms=round((time.perf_counter() - s3_t0) * 1000, 3),
                summary=(
                    f"Verified {verification_report.verified_claims}/{verification_report.total_claims_checked} claims with exact span offsets; "
                    f"rejected {verification_report.rejected_ungrounded_claims} ungrounded claim(s)."
                ),
                tool_calls=s3_tools,
                metrics={
                    "verified_claims": verification_report.verified_claims,
                    "rejected_ungrounded": verification_report.rejected_ungrounded_claims,
                    "citation_accuracy_pct": verification_report.citation_accuracy_pct,
                },
            )
        )

        # Stage 4: OUTPUT & PERSISTENCE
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
