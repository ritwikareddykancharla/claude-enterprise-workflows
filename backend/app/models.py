"""Typed Pydantic v2 schemas for multi-PDF packets, verbatim citations, checkpoints, and workflows."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


ProviderName = Literal["anthropic", "bedrock"]
WorkflowStageName = Literal["retrieval", "synthesis", "verification", "output"]
JobStepName = Literal["ingesting", "extracting", "verifying", "complete"]
SeverityLevel = Literal["critical", "high", "medium", "low"]


class VerifiedCitation(BaseModel):
    """Strict verbatim citation schema enforced before DB persistence and UI highlight rendering."""

    doc_id: str = Field(..., min_length=1)
    start_char: int = Field(..., ge=0)
    end_char: int = Field(..., gt=0)
    quote: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "VerifiedCitation":
        if self.end_char <= self.start_char:
            raise ValueError(
                f"end_char ({self.end_char}) must be greater than start_char ({self.start_char})"
            )
        return self


class ParsedDocument(BaseModel):
    """Normalized document extracted from uploaded PDF or JSON packet with deterministic char offsets."""

    doc_id: str = Field(..., min_length=1)
    filename: str = Field(..., min_length=1)
    title: str = Field(default="")
    doc_type: Literal["MSA", "SOP", "DPA", "SLA", "Runbook", "Policy", "Addendum"] = "SOP"
    page_count: int = Field(default=1, ge=1)
    char_count: int = Field(default=0, ge=0)
    text: str = Field(..., min_length=1)
    page_offsets: List[Dict[str, int]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _populate_defaults(self) -> "ParsedDocument":
        if not self.title:
            self.title = self.filename
        self.char_count = len(self.text)
        return self


class DocumentItem(BaseModel):
    doc_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    doc_type: Literal["MSA", "SOP", "DPA", "SLA", "Runbook", "Policy", "Addendum"] = "SOP"
    version: str = "1.0"
    effective_date: str = "2026-01-15"
    page_count: int = Field(default=6, ge=1)
    content: str = Field(..., min_length=10)


class DocumentPacket(BaseModel):
    packet_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    domain: str = Field(default="Enterprise Risk & Compliance")
    description: str = ""
    total_pages: int = Field(default=20, ge=1)
    documents: List[DocumentItem] = Field(..., min_length=1)
    created_at: Optional[str] = None


class PacketCreateRequest(BaseModel):
    packet_id: Optional[str] = None
    title: str = Field(..., min_length=3)
    domain: str = "Enterprise Operations"
    description: str = ""
    documents: List[DocumentItem] = Field(..., min_length=1)


class SpanCitation(BaseModel):
    doc_id: str
    doc_title: str
    span_start: int = Field(..., ge=0)
    span_end: int = Field(..., gt=0)
    quote: str = Field(..., min_length=1)

    def to_verified_citation(self) -> VerifiedCitation:
        return VerifiedCitation(
            doc_id=self.doc_id,
            start_char=self.span_start,
            end_char=self.span_end,
            quote=self.quote,
        )


class ExtractedObligation(BaseModel):
    obligation_id: str
    topic: str
    owner: str
    requirement: str
    metric_key: str
    metric_value: str
    severity: SeverityLevel = "high"
    citation: SpanCitation
    verified_citation: Optional[VerifiedCitation] = None
    verified: bool = False


class ContradictionItem(BaseModel):
    contradiction_id: str
    topic: str
    metric_key: str
    severity: SeverityLevel = "critical"
    summary: str
    value_a: str
    value_b: str
    citation_a: SpanCitation
    citation_b: SpanCitation
    verified_citation_a: Optional[VerifiedCitation] = None
    verified_citation_b: Optional[VerifiedCitation] = None
    resolution_recommendation: str
    verified: bool = False


class RejectedClaim(BaseModel):
    claim_id: str
    claim_type: Literal["obligation", "contradiction"]
    reason: str
    raw_excerpt: str


class VerificationReport(BaseModel):
    total_claims_checked: int
    verified_claims: int
    rejected_ungrounded_claims: int
    citation_accuracy_pct: float
    strict_verification_passed: bool
    rejected_details: List[RejectedClaim] = Field(default_factory=list)


class MCPToolCallRecord(BaseModel):
    call_id: str
    tool_name: str
    stage: WorkflowStageName
    arguments: Dict[str, Any]
    result_summary: str
    duration_ms: float
    schema_valid: bool = True


class WorkflowStageEvent(BaseModel):
    stage: WorkflowStageName
    status: Literal["started", "completed", "failed"] = "completed"
    elapsed_ms: float
    summary: str
    tool_calls: List[MCPToolCallRecord] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)


class TokenUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    estimated_cost_usd: float


class WorkflowRunRequest(BaseModel):
    packet_id: Optional[str] = "pkt-finops-msa-01"
    provider: ProviderName = "bedrock"
    model: Optional[str] = None
    enable_prompt_caching: bool = True
    inject_ungrounded_probe: bool = False
    custom_packet: Optional[PacketCreateRequest] = None


class WorkflowRunResult(BaseModel):
    run_id: str
    packet_id: str
    packet_title: str
    provider: ProviderName
    model: str
    execution_mode: Literal["live_api", "deterministic_grounded"] = "deterministic_grounded"
    prompt_caching_enabled: bool
    cache_hit: bool
    cache_control_header: str
    stages: List[WorkflowStageEvent]
    mcp_tool_calls: List[MCPToolCallRecord]
    obligations: List[ExtractedObligation]
    contradictions: List[ContradictionItem]
    verification: VerificationReport
    executive_summary: str
    token_usage: TokenUsage
    latency_ms: float
    created_by: str
    created_at: str


class JobCreateRequest(BaseModel):
    packet_id: Optional[str] = "pkt-finops-msa-01"
    title: Optional[str] = None
    provider: Optional[ProviderName] = None
    model: Optional[str] = None
    enable_prompt_caching: bool = True
    inject_ungrounded_probe: bool = False
    documents: Optional[List[ParsedDocument]] = None


class JobCheckpointRecord(BaseModel):
    job_id: str
    step_name: JobStepName
    payload: Dict[str, Any]
    created_at: str


class JobResponse(BaseModel):
    job_id: str
    packet_id: str
    title: str
    provider: ProviderName
    model: str
    enable_prompt_caching: bool
    status: str
    document_count: int
    documents: List[ParsedDocument]
    checkpoints: List[JobCheckpointRecord] = Field(default_factory=list)
    stream_url: str
    api_stream_url: str
    created_by: str
    created_at: str


class TokenRequest(BaseModel):
    email: str = "analyst@deloitte-studio.ai"
    password: str = "studio-demo-password"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: Dict[str, Any]
