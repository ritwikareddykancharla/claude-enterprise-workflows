# Claude Enterprise Knowledge & Workflow Studio

**Full-Stack Anthropic Claude + AWS Bedrock + MCP Enterprise Knowledge & Contradiction Analysis Platform**

A standalone, production-grade agentic workflow studio that ingests multi-document enterprise packets (SOPs, Vendor MSAs, DPAs, Security SLAs, and DR Runbooks), streams a 4-stage typed Server-Sent Events (SSE) analysis pipeline (`retrieval -> synthesis -> verification -> output`) powered by a Model Context Protocol (MCP) JSON-RPC 2.0 server, detects cross-document SLA/policy contradictions with exact `(doc_id, span_start, span_end)` citations, and enforces a strict verbatim verification gate rejecting ungrounded claims before database persistence.

---


## System Architecture (Excalidraw)

![Architecture Diagram](./docs/architecture.svg)

> Editable Excalidraw source: [`docs/architecture.excalidraw`](./docs/architecture.excalidraw)

## Measured Benchmark Metrics (`benchmarks/results.json`)

Executed across **25 realistic multi-document enterprise packets** (`16–40` equivalent pages each, avg `28` pages) via `python3 benchmarks/run_benchmark.py`:

| Metric | Measured Result | Notes |
| --- | --- | --- |
| **p95 Workflow Latency (Uncached)** | **`5.637 ms`** | Full corpus prefill/hashing + 4-stage MCP extraction (`p50: 4.236 ms`) |
| **p95 Workflow Latency (Prompt Cached)** | **`0.821 ms`** | **`85.44%` latency reduction** via SHA-256 prefix caching (`p50: 0.657 ms`) |
| **Structured Tool Schema Pass Rate** | **`250 / 250` (`100.0%`)** | Strict JSON Schema validation across 10 MCP tool calls × 25 packets |
| **Citation-Verified Accuracy** | **`100.0%` (`359 / 359` claims)** | Every emitted obligation & contradiction verified verbatim against exact source spans |
| **Ungrounded Claims Caught & Rejected** | **`13 / 13` (`100.0%`)** | Synthetic hallucination probes blocked at Stage 3 prior to DB persistence |
| **Cross-Document Contradiction Recall** | **`100.0%`** | All planted MSA/DPA/Runbook SLA conflicts surfaced with dual-span provenance |
| **Avg Token Cost per Packet (USD)** | **`$0.0619` -> `$0.0207`** | **`66.51%` cost savings** with ephemeral prompt caching (`cache_control` / `cachePoint`) |

---

## Core Architecture & Capabilities

1. **Python FastAPI + PostgreSQL/SQLite Backend (`backend/`)**:
   - **REST + Typed SSE Streaming** (`POST /api/workflows/stream`) emitting live `retrieval -> synthesis -> verification -> output` stage events.
   - **HS256 JWT Authentication** (`POST /api/auth/token`, `POST /api/auth/demo-token`, `GET /api/auth/me`) with zero native binary dependencies.
   - **Dual-Backend Persistence (`backend/app/db.py`)**: Defaults to local SQLite (`workflow_studio.db`) and seamlessly switches to PostgreSQL 16 via `DATABASE_URL` in Docker.
   - **MCP JSON-RPC 2.0 Server (`backend/app/mcp_server.py`)**: 5 strictly-typed document-packet tools with JSON Schema validation and exact character-span grounding.
2. **Unified Provider Abstraction Layer (`backend/app/providers.py`)**:
   - Identical structured tool schemas across **Anthropic Direct API** (`claude-sonnet-4-5`, `claude-haiku-4-5`) and **AWS Bedrock** (`anthropic.claude-3-5-sonnet-20241022-v2:0`, `us.amazon.nova-lite-v1:0`).
   - Ephemeral prompt caching headers (`cache_control: ephemeral` on Anthropic, `cachePoint: default` on Bedrock Converse).
   - Exponential backoff with jitter and 3-state circuit breaker (`closed -> open -> half_open`) on `429`/`529` throttling.
3. **Create UI Pro Web App (`frontend/` — Theme: `prism`)**:
   - Built with **React 19**, **TypeScript**, **Tailwind CSS v4**, **Create UI Pro** components, and `@create-ui/assets/icons` with `data-theme="prism"` (Violet · Pink · Cyan) and light/dark mode.
   - Collapsible `Sidebar`, `Breadcrumb`, `SegmentedControl` provider switcher, Prompt Caching toggle, and live HS256 JWT session badge.
   - **4 Interactive Views**: Workflow Studio (SSE `ChainOfThought`, `ChatTool` MCP invocations, inline side-by-side contradiction diff cards, custom packet uploader, adversarial probe toggle), Packet & Audit Registry, Benchmarks & Caching (4 `Sparkline` KPI cards + interactive 25-packet latency chart + WebGL `MeshGradient` card), and Architecture & MCP RPC Inspector.
4. **Serverless AWS Deployment (`backend/lambda_handler.py` & `scripts/deploy_cloudfront.sh`)**:
   - Lightweight stdlib + boto3 Lambda Function URL origin behind CloudFront `/api/*` with S3 OAC hosting `frontend/dist/`.

See [ARCHITECTURE.md](./ARCHITECTURE.md) for full Mermaid system diagrams and MCP schema specifications.

---

## Quick Start

### 1. Local Backend + Benchmark + Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the 25-packet regression benchmark (regenerates benchmarks/results.json)
python3 benchmarks/run_benchmark.py

# Run full pytest suite (36 tests including 25 deterministic packet regressions)
pytest

# Start FastAPI server on http://localhost:8000
uvicorn backend.app.main:app --reload --port 8000
```

### 2. Create UI Pro Frontend

```bash
cd frontend
npm ci
npm run dev      # http://localhost:5173 (proxies /api/* -> localhost:8000)
npm run build    # Production TypeScript + Vite bundle
```

### 3. Docker Compose (FastAPI + PostgreSQL 16 + Frontend)

```bash
docker compose up --build
```

### 4. Deploy to AWS CloudFront + S3 OAC + Lambda Function URL

```bash
cd frontend && npm run build && cd ..
AWS_REGION=us-west-2 ./scripts/deploy_cloudfront.sh
```
