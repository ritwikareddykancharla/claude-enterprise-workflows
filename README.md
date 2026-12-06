# Claude Enterprise Knowledge & Workflow Studio

**Production Multi-PDF Enterprise Audit Platform — FastAPI, React/TypeScript, PostgreSQL Checkpoints, Unified Anthropic & AWS Bedrock Prompt Caching, Verbatim Citation Verification, Docker, Kubernetes & CI/CD**

A full-stack enterprise knowledge-work automation platform designed for regulated legal, security, procurement, and SRE teams reviewing multi-document vendor packets (Master Services Agreements, Data Processing Addenda, Security Policies, and Disaster Recovery Runbooks).

> **Live Demo (AWS CloudFront + Lambda):** [https://d83yttjnjy3qg.cloudfront.net/](https://d83yttjnjy3qg.cloudfront.net/)

---

## Enterprise Problem & End-to-End Walkthrough

In financial services, healthcare, supply chain, and federal engagements, approving a single vendor packet requires cross-checking 2–5 independent PDFs owned by different teams: legal drafts the MSA (`72-hour` breach notice, `4-hour` RTO, `7-year` SEC audit log retention), privacy signs the DPA (`24-hour` breach notice), and platform SREs maintain the DR Runbook (`15-minute` failover target, `90-day` S3 log purge). Naive LLM scripts break down in production across four concrete failure modes:

1. **Uncached Multi-Turn Spend & Cloud Throttling:** Re-sending 20–40 pages of shared contract text across extraction, contradiction detection, and audit summary turns multiplies input token spend, while unguarded API clients crash on Anthropic `429/529` or AWS Bedrock `ThrottlingException`.
2. **Re-Billing on Browser Reload:** Long-running multi-document streams restart from scratch when a user refreshes the page or drops VPN connectivity, re-invoking Claude and double-billing tokens.
3. **Ungrounded or Paraphrased Citations:** Regulated reviewers cannot sign off on summaries unless every extracted obligation and conflict maps verbatim to an exact `(doc_id, start_char, end_char)` slice in the uploaded PDF.
4. **Silent Unit-Mismatched Contradictions:** Chunk-only RAG retrieves isolated snippets and misses numeric collisions expressed in different units (`4 hours` vs. `15 minutes`; `7 years` vs. `90 days`).

### How Every Layer Works Together

- **Multi-PDF Ingestion (`backend/app/pdf_parser.py`):** `POST /api/jobs/upload` accepts 2–5 uploaded company PDFs via multipart form upload, extracts normalized text using `pypdf.PdfReader` with deterministic character offsets (`doc_id`, `filename`, `page_count`, `char_count`, `text`), and immediately persists the `ingesting` checkpoint.
- **Unified Claude Adapter (`backend/app/providers.py`):** A single Python wrapper switches cleanly via `PROVIDER=anthropic|bedrock` across **Claude Haiku 4.5** and **Claude Sonnet 4.6**. It attaches `cache_control: {"type": "ephemeral"}` on Anthropic Messages API and `{"cachePoint": {"type": "default"}}` on AWS Bedrock Converse, holds a static tool schema across multi-step turns so Step 1 writes the cache and Steps 2 & 3 hit cache reads, and wraps upstream calls with `tenacity` exponential jitter backoff (`wait_exponential_jitter`) plus a 3-state circuit breaker on `429`/`529`/`ThrottlingException`.
- **Resumable SSE + PostgreSQL Checkpoints (`backend/app/db.py`, `backend/app/workflow.py`):** Every completed stage (`ingesting` → `extracting` → `verifying` → `complete`) is saved into `job_checkpoints(job_id TEXT, step_name TEXT, payload JSONB, created_at TIMESTAMP, PRIMARY KEY(job_id, step_name))` (PostgreSQL via `DATABASE_URL`, with identical SQLite schema locally). Reconnecting to `GET /jobs/{job_id}/stream` (or `/api/jobs/{job_id}/stream`) replays already-checkpointed steps directly from the database (`replayed: true`, `claude_calls: 0`, `$0.00` re-billed) before continuing any uncompleted steps.
- **Verbatim Citation Verifier (`backend/app/verifier.py`):** Enforces Pydantic v2 `VerifiedCitation(doc_id: str, start_char: int, end_char: int, quote: str)` on every obligation and cross-document contradiction, verifying in Python that `doc_text[start_char:end_char] == quote` and rejecting any fabricated quote before PostgreSQL persistence and clickable UI highlight rendering.
- **Production Security, Containers & CI/CD:** HS256 JWT authentication via `PyJWT` (`/api/auth/token`, `/api/auth/me`, strict enforcement via `REQUIRE_AUTH=1`), `docker-compose.yml` (FastAPI + PostgreSQL 16 + Nginx web), Kubernetes manifest (`k8s/deployment.yaml` with Deployment, Service, ConfigMap, Secret refs, and liveness/readiness probes), and a 38-test 25-packet GitHub Actions Pytest suite.

---

## System Architecture

![Architecture Diagram](./docs/architecture.svg)

> Editable Excalidraw source: [`docs/architecture.excalidraw`](./docs/architecture.excalidraw) · Full sequence & topology diagrams: [`ARCHITECTURE.md`](./ARCHITECTURE.md)

---

## Live AWS Bedrock Benchmark Results (`benchmarks/results.json`)

Executed against **live AWS Bedrock Converse** (`us-west-2`) on **Claude Haiku 4.5** across **25 multi-document enterprise packets** (`150` real Bedrock Converse API calls: 3 steps × 2 modes × 25 packets). Every raw live Bedrock response is archived in [`benchmarks/live_bedrock_25packets.jsonl`](./benchmarks/live_bedrock_25packets.jsonl) and aggregated in [`benchmarks/results.json`](./benchmarks/results.json).

| Metric | Live Measured Result | Notes |
| --- | --- | --- |
| **Execution Mode & Calls** | **`live_aws_bedrock_converse` (`150` calls)** | 25 packets × 3 steps (`extract_obligations`, `detect_contradictions`, `compliance_audit_summary`) × 2 modes |
| **Avg Cost per 3-Step Packet (Uncached → Cached)** | **`$0.028158` → `$0.020250` (`-28.08%`)** | Full 3-step workflow including Step 1 cache write (`1.25×` write rate) |
| **Follow-up Turn Cost Reduction (Steps 2 & 3)** | **`-51.40%`** | Steps 2 & 3 read the warm shared document prefix at `$0.10/MTok` (90% input discount) |
| **Live Bedrock Prompt Cache Tokens** | **`119,029` write → `252,746` read** | Real `cacheWriteInputTokens` & `cacheReadInputTokens` via `cachePoint: {"type": "default"}` |
| **p95 Total 3-Step Latency (Uncached → Cached)** | **`12,885.6 ms` → `12,800.0 ms` (`-0.66%`)** | Server-reported Bedrock `metrics.latencyMs` (`p50: 11,610 ms → 11,615 ms`; output generation dominates ~5K-token Haiku latency) |
| **Pydantic v2 Schema Pass Rate** | **`150 / 150` (`100.0%`)** | Every live Bedrock `toolUse` response validated against strict Pydantic v2 models |
| **Python Verbatim Citation Verification Rate** | **`505 / 505` (`100.0%`)** | Every live Claude quote verified verbatim in `documents[doc_id].text` with exact `(start_char, end_char)` offsets |
| **Ground-Truth Contradiction Recall** | **`84 / 84` (`100.0%`)** | All planted breach SLA, RTO, audit retention, key rotation, and API quota conflicts matched |
| **Adversarial Hallucination Probes Rejected** | **`13 / 13` (`100.0%`)** | Fabricated quotes rejected deterministically by `backend/app/verifier.py` prior to persistence |
| **Total Live AWS API Spend** | **`$1.210211 USD`** | Measured across all 150 live Bedrock Converse calls |

> *Bedrock inference profile ID used in benchmark: `us.anthropic.claude-haiku-4-5-20251001-v1:0` (`$1.00`/MTok input, `$1.25`/MTok cache write, `$0.10`/MTok cache read, `$5.00`/MTok output; minimum 4,096 tokens before `cachePoint`). Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6`) is also supported via `BEDROCK_MODEL`.*

---

## Quick Start

### 1. Local Backend, Tests & Benchmark Verification

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Validate committed live AWS Bedrock benchmark artifacts (no AWS creds needed)
python3 benchmarks/run_benchmark.py --verify-only

# Run full 38-test pytest suite (25-packet regressions, pypdf, tenacity, PyJWT, SSE checkpoint replay)
pytest -v

# Start FastAPI server on http://localhost:8000
PROVIDER=bedrock uvicorn backend.app.main:app --reload --port 8000
```

### 2. Re-Run the Live AWS Bedrock 25-Packet Benchmark

```bash
eval "$(aws configure export-credentials --profile portfolio --format env)"
export AWS_REGION=us-west-2
python3 benchmarks/run_benchmark.py --limit 25 --max-workers 1 --min-interval 5.0
```

### 3. Docker Compose (FastAPI + PostgreSQL 16 + Nginx Web)

```bash
docker compose up --build
# API: http://localhost:8000/api/health
# Web: http://localhost:8080
```

### 4. Kubernetes Deployment

```bash
kubectl apply -f k8s/deployment.yaml
```

### 5. Deploy to AWS CloudFront + S3 OAC + Lambda Function URL

```bash
AWS_REGION=us-west-2 ./scripts/deploy_cloudfront.sh
```
