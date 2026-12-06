# Architecture — Claude Enterprise Knowledge & Workflow Studio

This document describes the production full-stack architecture for **Claude Enterprise Knowledge & Workflow Studio**: multi-PDF ingestion (`pypdf`), a unified Claude provider adapter (`PROVIDER=anthropic|bedrock`) with native prompt caching and `tenacity` backoff, resumable Server-Sent Events (SSE) backed by PostgreSQL `job_checkpoints`, deterministic verbatim citation verification (`VerifiedCitation`), PyJWT authentication, and containerized / serverless deployment (Docker Compose, Kubernetes `k8s/deployment.yaml`, and AWS CloudFront + Lambda).

## 1. End-to-End System Topology

```mermaid
flowchart LR
    subgraph Client["Web Studio & API Clients"]
        UI["Editorial Violet Ink Workbench (Multi-PDF Upload + SSE + Citation Highlights)"]
        JWT["PyJWT HS256 Bearer Session"]
        SSE["Resumable EventSource (/jobs/{job_id}/stream)"]
    end

    subgraph Edge["AWS Edge / Ingress"]
        CF["Amazon CloudFront Distribution (OAC)"]
        S3["Private S3 Bucket (web/index.html)"]
        K8S["Kubernetes Deployment + Service (k8s/deployment.yaml)"]
    end

    subgraph API["FastAPI & Serverless API Tier"]
        FastAPI["FastAPI Backend (backend/app/main.py)"]
        PDF["Multi-PDF Parser (pypdf.PdfReader)"]
        Lambda["AWS Lambda Function URL (backend/lambda_handler.py)"]
    end

    subgraph Core["Orchestration, MCP & Verification"]
        Engine["MultiDocumentWorkflowEngine (ingesting -> extracting -> verifying -> complete)"]
        Verifier["Verbatim Citation Verifier (backend/app/verifier.py)"]
        MCP["MCP JSON-RPC 2.0 Tool Server (5 Strict Schema Tools)"]
        Adapter["Unified Claude Adapter (PROVIDER=anthropic|bedrock + tenacity)"]
    end

    subgraph Providers["Anthropic Claude Models"]
        Anth["Anthropic Direct Messages API (cache_control: ephemeral)"]
        Bed["AWS Bedrock Converse (us.anthropic.claude-haiku-4-5-20251001-v1:0 / claude-sonnet-4-6, cachePoint: default)"]
    end

    subgraph Storage["Durable Persistence"]
        PG["PostgreSQL 16 (jobs, job_checkpoints JSONB, packets, workflow_runs, audit_events)"]
    end

    UI --> CF
    CF -->|"/"| S3
    CF -->|"/api/*"| Lambda
    UI -. "Docker / K8s" .-> K8S --> FastAPI
    FastAPI --> PDF --> Engine
    Lambda --> Engine
    Engine --> MCP
    Engine --> Adapter
    Engine --> Verifier
    Adapter -->|"cache_control: ephemeral + tenacity"| Anth
    Adapter -->|"cachePoint: default + tenacity"| Bed
    Engine --> PG
```

## 2. Resumable Checkpointed SSE Pipeline (`GET /jobs/{job_id}/stream`)

Every multi-PDF or enterprise packet job executes four checkpointed stages (`ingesting` → `extracting` → `verifying` → `complete`). Each completed step is persisted to `job_checkpoints(job_id TEXT, step_name TEXT, payload JSONB, created_at TIMESTAMP, PRIMARY KEY(job_id, step_name))`. Reconnecting or refreshing the browser replays already-checkpointed steps directly from PostgreSQL (`replayed: true`, `claude_calls: 0`, `$0.00` re-billing) before continuing any remaining uncompleted steps.

```mermaid
sequenceDiagram
    participant Client as Browser / Client
    participant API as FastAPI (/api/jobs/upload & /jobs/{id}/stream)
    participant PDF as pypdf.PdfReader
    participant Adapter as Claude Adapter (Anthropic / Bedrock + tenacity)
    participant Verifier as Verbatim Verifier (verifier.py)
    participant PG as PostgreSQL (job_checkpoints)

    Client->>API: POST /api/jobs/upload (2-5 PDFs, Bearer JWT)
    API->>PDF: Extract normalized text + deterministic char offsets
    API->>PG: INSERT jobs + INSERT job_checkpoints(step='ingesting')
    API-->>Client: 201 Created { job_id, stream_url: "/jobs/{id}/stream" }

    Client->>API: GET /jobs/{id}/stream (SSE)
    API->>PG: SELECT * FROM job_checkpoints WHERE job_id = ?
    API-->>Client: event: step { step: "ingesting", replayed: true, claude_calls: 0 }

    API->>Adapter: Converse/Messages (shared packet + cachePoint/cache_control)
    Adapter-->>API: Structured tool JSON + real usage/cacheRead tokens
    API->>PG: INSERT job_checkpoints(step='extracting', payload JSONB)
    API-->>Client: event: step { step: "extracting", replayed: false }

    API->>Verifier: Assert doc_text[start_char:end_char] == quote for every claim
    Verifier-->>API: Verified obligations/contradictions + rejected ungrounded claims
    API->>PG: INSERT job_checkpoints(step='verifying', payload JSONB)
    API-->>Client: event: step { step: "verifying", replayed: false }

    API->>PG: INSERT job_checkpoints(step='complete', payload JSONB)
    API-->>Client: event: step { step: "complete", replayed: false }

    Note over Client,PG: Browser Refresh / Reconnect -> Zero Claude API Calls
    Client->>API: GET /jobs/{id}/stream (reconnect)
    API->>PG: SELECT * FROM job_checkpoints WHERE job_id = ?
    API-->>Client: Replays all 4 steps with replayed: true, claude_calls: 0
```

## 3. Unified Claude Adapter (`PROVIDER=anthropic|bedrock`) & Prompt Caching

`backend/app/providers.py` wraps both providers behind one `LLMProvider` contract:

| Capability | Anthropic Direct API (`PROVIDER=anthropic`) | AWS Bedrock Converse (`PROVIDER=bedrock`) |
| --- | --- | --- |
| **Verified Active Claude Models** | `claude-haiku-4-5-20251001`, `claude-sonnet-4-6` | `us.anthropic.claude-haiku-4-5-20251001-v1:0`, `us.anthropic.claude-sonnet-4-6` |
| **Prompt Caching Protocol** | `cache_control: {"type": "ephemeral"}` on the shared document block | `{"cachePoint": {"type": "default"}}` immediately after the shared document text block |
| **Static Multi-Step Cache Prefix** | Identical static tool list + system corpus across Steps 1–3 so Step 1 writes cache and Steps 2–3 hit `cache_read_input_tokens` | Identical static `toolConfig` + `system` + `cachePoint` across Steps 1–3 so Step 1 writes cache and Steps 2–3 hit `cacheReadInputTokens` |
| **Retry & Resilience** | `tenacity` `wait_exponential_jitter` on HTTP `429`/`529` + 3-state Circuit Breaker (`closed -> open -> half_open`) | `tenacity` `wait_exponential_jitter` on `ThrottlingException`/`ServiceUnavailableException`/`TooManyRequestsException` + Circuit Breaker |
| **Structured Output** | Canonical MCP JSON Schema mapped to Anthropic `tools[].input_schema` | Canonical MCP JSON Schema mapped to Bedrock `toolConfig.tools[].toolSpec.inputSchema.json` |

## 4. Verbatim Citation Verification (`backend/app/verifier.py`)

Every extracted obligation and cross-document contradiction is validated through Pydantic v2 `VerifiedCitation(doc_id: str, start_char: int, end_char: int, quote: str)`:
- Confirms `doc_id` exists in the ingested packet.
- Verifies verbatim substring presence in `documents[doc_id].text` and aligns exact `(start_char, end_char)` offsets so `doc_text[start_char:end_char] == quote`.
- Rejects any hallucinated or paraphrased claim prior to PostgreSQL persistence and UI highlight rendering.

## 5. Production Packaging & Deployment

- **Authentication (`backend/app/auth.py`)**: HS256 JWT issuance and verification via `PyJWT` (`/api/auth/token`, `/api/auth/demo-token`, `/api/auth/me`) with `REQUIRE_AUTH=1` strict enforcement mode.
- **Containers & Orchestration**: `Dockerfile`, `docker-compose.yml` (FastAPI + PostgreSQL 16 + Nginx web), and `k8s/deployment.yaml` (Deployment, Service, ConfigMap, Secret references, liveness/readiness probes).
- **CI/CD (`.github/workflows/ci.yml`)**: Automated GitHub Actions workflow running the 25-packet Pytest regression suite (`pypdf`, `tenacity`, `PyJWT`, `VerifiedCitation`, SSE `job_checkpoints` replay) and validating committed live Bedrock benchmark artifacts.
