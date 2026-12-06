"""FastAPI backend for Claude Enterprise Knowledge & Workflow Studio."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.app.auth import (
    authenticate_user,
    create_access_token,
    get_current_user,
    get_optional_user,
)
from backend.app.config import settings
from backend.app.db import db_store
from backend.app.mcp_server import MCPDocumentServer
from backend.app.models import (
    DocumentPacket,
    PacketCreateRequest,
    TokenRequest,
    TokenResponse,
    WorkflowRunRequest,
    WorkflowRunResult,
)
from backend.app.workflow import workflow_engine

app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Full-stack Claude + AWS Bedrock + MCP enterprise knowledge workflow studio "
        "with typed SSE streaming, prompt caching, and verbatim span-citation verification."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "database_backend": "postgresql" if db_store.is_postgres else "sqlite",
        "providers": {
            "anthropic": [settings.anthropic_model, settings.anthropic_fast_model],
            "bedrock": [settings.bedrock_model, settings.bedrock_fast_model],
        },
        "prompt_caching_default": settings.enable_prompt_caching,
        "packets_loaded": len(db_store.list_packets()),
    }


@app.post("/api/auth/token", response_model=TokenResponse)
def issue_token(payload: TokenRequest) -> TokenResponse:
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(
        subject=user["email"],
        name=user["name"],
        role=user["role"],
        tenant=user["tenant"],
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_ttl_seconds,
        user=user,
    )


@app.post("/api/auth/demo-token", response_model=TokenResponse)
def issue_demo_token() -> TokenResponse:
    user = {
        "email": "analyst@deloitte-studio.ai",
        "name": "Elena Vance",
        "role": "principal_ai_architect",
        "tenant": "enterprise-advisory-us",
    }
    token = create_access_token(
        subject=user["email"],
        name=user["name"],
        role=user["role"],
        tenant=user["tenant"],
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_ttl_seconds,
        user=user,
    )


@app.get("/api/auth/me")
def get_me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return {"authenticated": True, "user": user}


@app.get("/api/packets", response_model=List[DocumentPacket])
def list_packets() -> List[DocumentPacket]:
    return db_store.list_packets()


@app.get("/api/packets/{packet_id}", response_model=DocumentPacket)
def get_packet(packet_id: str) -> DocumentPacket:
    pkt = db_store.get_packet(packet_id)
    if not pkt:
        raise HTTPException(status_code=404, detail=f"Packet '{packet_id}' not found")
    return pkt


@app.post("/api/packets", response_model=DocumentPacket, status_code=201)
def create_packet(
    payload: PacketCreateRequest,
    _user: Dict[str, Any] = Depends(get_optional_user),
) -> DocumentPacket:
    packet_id = payload.packet_id or f"pkt-{uuid.uuid4().hex[:8]}"
    total_pages = sum(d.page_count for d in payload.documents)
    pkt = DocumentPacket(
        packet_id=packet_id,
        title=payload.title,
        domain=payload.domain,
        description=payload.description,
        total_pages=total_pages,
        documents=payload.documents,
    )
    return db_store.save_packet(pkt)


@app.post("/api/workflows/run", response_model=WorkflowRunResult)
def run_workflow(
    payload: WorkflowRunRequest,
    user: Dict[str, Any] = Depends(get_optional_user),
) -> WorkflowRunResult:
    try:
        return workflow_engine.run_workflow(
            payload,
            actor=str(user.get("sub", "analyst@deloitte-studio.ai")),
            persist=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/workflows/stream")
async def stream_workflow(
    payload: WorkflowRunRequest,
    step_delay_ms: int = Query(default=60, ge=0, le=500),
    user: Dict[str, Any] = Depends(get_optional_user),
) -> StreamingResponse:
    """Typed Server-Sent Events (SSE) endpoint streaming retrieval -> synthesis -> verification -> output."""
    if payload.custom_packet is None and payload.packet_id:
        if db_store.get_packet(payload.packet_id) is None:
            raise HTTPException(status_code=404, detail=f"Packet '{payload.packet_id}' not found")

    generator = workflow_engine.stream_workflow_events(
        payload,
        actor=str(user.get("sub", "analyst@deloitte-studio.ai")),
        step_delay_s=step_delay_ms / 1000.0,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/workflows/runs")
def list_workflow_runs(limit: int = Query(default=25, ge=1, le=200)) -> Dict[str, Any]:
    runs = db_store.list_runs(limit=limit)
    return {"count": len(runs), "runs": runs}


@app.get("/api/workflows/runs/{run_id}", response_model=WorkflowRunResult)
def get_workflow_run(run_id: str) -> WorkflowRunResult:
    run = db_store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Workflow run '{run_id}' not found")
    return run


@app.get("/api/mcp/tools")
def list_mcp_tools() -> Dict[str, Any]:
    server = MCPDocumentServer()
    return {
        "protocol": "MCP JSON-RPC 2.0",
        "server": "claude-enterprise-document-mcp",
        "tools": server.list_tools(),
    }


@app.post("/api/mcp/rpc")
def mcp_jsonrpc(payload: Dict[str, Any]) -> Dict[str, Any]:
    server = MCPDocumentServer({p.packet_id: p for p in db_store.list_packets()})
    return server.handle_jsonrpc(payload)


@app.get("/api/benchmark")
def get_benchmark_results() -> Dict[str, Any]:
    path = settings.benchmark_results_path
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Benchmark results not yet generated. Run `python3 benchmarks/run_benchmark.py`.",
        )
    return json.loads(path.read_text(encoding="utf-8"))
