# Architecture — Claude Enterprise Knowledge & Workflow Studio

This document details the full-stack architecture, 4-stage typed SSE workflow pipeline, Model Context Protocol (MCP) JSON-RPC 2.0 tool server, dual-provider LLM abstraction (**Anthropic Direct API** + **AWS Bedrock**), and AWS CloudFront/Lambda deployment topology.

## 1. End-to-End System Topology

```mermaid
flowchart LR
    subgraph Client["Create UI Pro Frontend (React 19 · Prism Theme)"]
        UI["Workflow Studio / Registry / Benchmarks / MCP Inspector"]
        JWT["HS256 JWT Session"]
        SSE["Typed EventSource / SSE Consumer"]
    end

    subgraph Edge["AWS Edge / Local Dev"]
        CF["CloudFront Distribution (OAC)"]
        S3["Private S3 Bucket (frontend/dist)"]
    end

    subgraph API["Backend API Layer"]
        FastAPI["FastAPI App (backend/app/main.py)"]
        Lambda["AWS Lambda Function URL (backend/lambda_handler.py)"]
    end

    subgraph Core["Agentic Workflow & MCP Engine"]
        Engine["MultiDocumentWorkflowEngine (4 Typed Stages)"]
        MCP["MCP JSON-RPC 2.0 Server (5 Strict Schema Tools)"]
        Router["Unified LLMProvider Abstraction + Circuit Breaker"]
    end

    subgraph Providers["Foundation Model Providers"]
        Anth["Anthropic Direct API (claude-sonnet-4-5 / claude-haiku-4-5)"]
        Bed["AWS Bedrock Converse (claude-3-5-sonnet-v2 / nova-lite-v1)"]
    end

    subgraph Storage["Persistence & Audit"]
        DB["PostgreSQL 16 (Docker) / SQLite (Local)"]
    end

    UI --> CF
    CF -->|"/"| S3
    CF -->|"/api/*"| Lambda
    UI -. "Local Dev / Docker" .-> FastAPI
    FastAPI --> Engine
    Lambda --> Engine
    Engine --> MCP
    Engine --> Router
    Router -->|"cache_control: ephemeral"| Anth
    Router -->|"cachePoint: default"| Bed
    Engine --> DB
```

## 2. Four-Stage Typed SSE Pipeline & Strict Verification Gate

Every enterprise packet (SOPs, Vendor MSAs, DPAs, Operational Runbooks) executes through four deterministic, observable stages streamed over Server-Sent Events (`POST /api/workflows/stream`):

```mermaid
sequenceDiagram
    participant Client as React Workflow Studio
    participant API as FastAPI SSE (/api/workflows/stream)
    participant MCP as MCP Document Server (JSON-RPC 2.0)
    participant LLM as Provider Router (Anthropic / Bedrock)
    participant DB as SQLite / PostgreSQL Store

    Client->>API: POST /api/workflows/stream (JWT, packet_id, provider, caching)
    rect rgb(124, 58, 237, 0.08)
        Note over API,MCP: Stage 1: RETRIEVAL
        API->>MCP: mcp_list_packet_documents & mcp_search_packet_clauses
        MCP-->>API: Indexed corpus & candidate clause spans (or SHA-256 prefix cache hit)
        API-->>Client: event: stage { stage: "retrieval", tool_calls, elapsed_ms }
    end

    rect rgb(236, 72, 153, 0.08)
        Note over API,LLM: Stage 2: SYNTHESIS
        API->>MCP: mcp_extract_obligations & mcp_detect_contradictions
        MCP-->>API: Candidate obligations + dual-span conflicts
        API->>LLM: Synthesize brief (cache_control: ephemeral / cachePoint: default)
        LLM-->>API: Executive synthesis + token/cost telemetry
        API-->>Client: event: stage { stage: "synthesis", cache_hit, model }
    end

    rect rgb(6, 182, 212, 0.08)
        Note over API,MCP: Stage 3: VERIFICATION (Zero-Hallucination Gate)
        loop For every obligation & contradiction span
            API->>MCP: mcp_verify_span_citation(doc_id, span_start, span_end, quote)
            MCP-->>API: verified=true iff quote == doc.content[span_start:span_end]
        end
        Note over API: Reject & log any ungrounded / fabricated claim before persistence
        API-->>Client: event: stage { stage: "verification", rejected_ungrounded }
    end

    rect rgb(16, 185, 129, 0.08)
        Note over API,DB: Stage 4: OUTPUT & PERSISTENCE
        API->>DB: Persist verified WorkflowRunResult + audit_events row
        API-->>Client: event: stage { stage: "output", run_id }
        API-->>Client: event: complete { full WorkflowRunResult JSON }
    end
```

## 3. Dual-Provider Abstraction, Prompt Caching & Resilience

`backend/app/providers.py` defines a single `LLMProvider` contract implemented by both `AnthropicProvider` and `BedrockProvider`:

| Capability | Anthropic Direct API | AWS Bedrock Converse |
| --- | --- | --- |
| **Primary / Fast Models** | `claude-sonnet-4-5`, `claude-haiku-4-5` | `anthropic.claude-3-5-sonnet-20241022-v2:0`, `us.amazon.nova-lite-v1:0` |
| **Tool Schema Mapping** | Canonical MCP JSON Schema -> `input_schema` | Canonical MCP JSON Schema -> `toolSpec.inputSchema.json` |
| **Prompt Caching Protocol** | `anthropic-beta: prompt-caching-2024-07-31` + `cache_control: {"type": "ephemeral"}` | Bedrock Converse `cachePoint: {"type": "default"}` |
| **Prefix Warm Tracking** | SHA-256 `(provider, model, packet_id, corpus)` with 300s ephemeral TTL | Identical SHA-256 warm-prefix tracking + Stage 1/2 indexed span reuse |
| **Throttling & Fault Tolerance** | Exponential backoff + jitter on HTTP `429`/`529` + 3-state Circuit Breaker (`closed -> open -> half_open`) | Exponential backoff + jitter on `ThrottlingException`/`ServiceUnavailableException` + identical Circuit Breaker |

## 4. MCP JSON-RPC 2.0 Tool Contracts

`backend/app/mcp_server.py` exposes 5 strictly validated tools via `GET /api/mcp/tools` and `POST /api/mcp/rpc`:

1. `mcp_list_packet_documents` — Enumerates documents, versions, page counts, and character lengths in a packet.
2. `mcp_search_packet_clauses` — Locates candidate normative clauses across documents with exact character offsets.
3. `mcp_extract_obligations` — Normalizes contractual/operational commitments (breach SLA hours, RTO minutes, retention days, key rotation cadence, API burst quotas) and attaches `(doc_id, span_start, span_end)` citations.
4. `mcp_detect_contradictions` — Cross-references normalized obligations across distinct documents to flag numeric/SLA conflicts with dual-span provenance and remediation guidance.
5. `mcp_verify_span_citation` — Deterministic verification gate asserting `doc_id` existence, span bounds, and verbatim match against `doc.content[span_start:span_end]`.
