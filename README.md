# Claude Enterprise Knowledge & Workflow Studio

[![Live Demo](https://img.shields.io/badge/Live_Console-AWS_CloudFront-6D28D9?style=for-the-badge)](https://d83yttjnjy3qg.cloudfront.net/)
[![CI Suite](https://github.com/ritwikareddykancharla/claude-enterprise-workflows/actions/workflows/ci.yml/badge.svg)](https://github.com/ritwikareddykancharla/claude-enterprise-workflows/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](./requirements.txt)
[![FastAPI + Postgres](https://img.shields.io/badge/Backend-FastAPI_%2B_PostgreSQL_JSONB-059669?style=flat-square)](./backend/app/db.py)
[![Prompt Caching](https://img.shields.io/badge/Claude_Caching-Anthropic_%26_Bedrock-B45309?style=flat-square)](./backend/app/providers.py)
[![Kubernetes](https://img.shields.io/badge/Deploy-Docker_%2B_K8s_%2B_Lambda-0369A1?style=flat-square)](./k8s/deployment.yaml)

**Production Multi-PDF Enterprise Claude Workflow Platform** — engineered with **FastAPI**, **React/TypeScript**, **`pypdf` deterministic character-offset extraction**, a **unified Anthropic Direct & AWS Bedrock Claude adapter (`Claude Haiku 4.5` & `Claude Sonnet 4.6`) with prompt caching (`cache_control: ephemeral` / `cachePoint: default`)**, **`tenacity` jitter backoff + 3-state circuit breaker**, **resumable SSE backed by PostgreSQL `job_checkpoints JSONB` (`$0.00` reload replay)**, **Pydantic v2 `VerifiedCitation` Python substring verification**, **HS256 `PyJWT` authentication**, **Docker Compose**, and **Kubernetes manifests**.

> **Live Multi-PDF Workbench & 25-Packet Bedrock Benchmark Explorer:** [https://d83yttjnjy3qg.cloudfront.net/](https://d83yttjnjy3qg.cloudfront.net/)

---

## System Architecture & Execution Sequence

### 1. System & Data-Flow Architecture

![System Architecture](./docs/architecture.svg)

> Editable Excalidraw v2 source: [`docs/architecture.excalidraw`](./docs/architecture.excalidraw) · Detailed topology & ADRs: [`ARCHITECTURE.md`](./ARCHITECTURE.md)

### 2. Multi-Turn Prompt Caching, Verbatim Verification & Zero-Cost Reload Sequence

![Execution Sequence](./docs/sequence_diagram.svg)

> Editable Excalidraw v2 source: [`docs/sequence_diagram.excalidraw`](./docs/sequence_diagram.excalidraw)

---

## Real Enterprise Use Case & Production Failure Modes

In regulated financial services, healthcare, supply chain, and public-sector engagements, onboarding a single enterprise vendor requires cross-auditing **2–5 independent PDFs owned by different teams**: legal counsel negotiates the Master Services Agreement (`72-hour` breach notice, `4-hour` RTO, `7-year` SEC audit log retention), privacy officers amend the Data Processing Addendum (`24-hour` breach notice), and platform SREs maintain the Disaster Recovery Runbook (`15-minute` failover target, `90-day` S3 log purge). Naive multi-turn LLM scripts break in production across four concrete failure modes — and every layer in this codebase directly resolves one of them:

1. **Uncached Multi-Turn Token Spend & Upstream 429/529 Failures:**  
   Re-sending 16–40 pages (~5,000+ input tokens) of shared vendor contracts across obligation extraction, cross-document contradiction detection, and executive compliance summary turns multiplies input token spend. Under enterprise concurrency, unguarded clients also fail mid-packet on Anthropic `429/529` or AWS Bedrock `ThrottlingException`.  
   **Production Fix:** [`backend/app/providers.py`](./backend/app/providers.py) provides a single provider-agnostic Claude adapter (`PROVIDER=anthropic|bedrock`) supporting **Claude Haiku 4.5** and **Claude Sonnet 4.6**. By freezing the system prompt, tool definitions, and shared document block across all three turns behind `cache_control: {"type": "ephemeral"}` (Anthropic Direct) or `{"cachePoint": {"type": "default"}}` (AWS Bedrock Converse), Step 1 writes the prefix cache once (`119,029` tokens across 25 packets) and Steps 2 & 3 hit cache reads (`252,746` tokens at a 90% input discount) — cutting **total 3-step cost by -28.08%** and **follow-up turn cost by -51.40%**, wrapped in `tenacity` `wait_exponential_jitter` backoff and a 3-state `CircuitBreaker`.

2. **Double-Billing & Lost Progress When Browsers Reload Mid-Stream:**  
   Multi-document Claude pipelines run 11–13 seconds end-to-end. When a reviewer reloads their browser or drops VPN mid-stream, stateless SSE endpoints restart from scratch — re-invoking Claude, double-billing tokens, and discarding completed stages.  
   **Production Fix:** [`backend/app/db.py`](./backend/app/db.py) and [`backend/app/workflow.py`](./backend/app/workflow.py) checkpoint every completed stage (`ingesting` → `extracting` → `verifying` → `complete`) into `job_checkpoints(job_id TEXT, step_name TEXT, payload JSONB, created_at TIMESTAMP, PRIMARY KEY(job_id, step_name))` (PostgreSQL via `DATABASE_URL`, with identical SQLite parity locally). Reconnecting to `GET /jobs/{job_id}/stream` (or `/api/jobs/{job_id}/stream`) replays saved stages directly from the database (`replayed: true`, **`0` Claude calls, `$0.00` re-billed**) before executing any remaining uncheckpointed step.

3. **Paraphrased or Fabricated Citations That Fail Legal Audit Sign-Off:**  
   Regulated legal and security teams cannot approve AI-generated risk summaries unless every obligation and contradiction links verbatim to the exact character offsets in the uploaded PDF.  
   **Production Fix:** [`backend/app/pdf_parser.py`](./backend/app/pdf_parser.py) extracts normalized text via `pypdf.PdfReader` with deterministic `(start_char, end_char)` coordinates, and [`backend/app/verifier.py`](./backend/app/verifier.py) enforces Pydantic v2 `VerifiedCitation(doc_id, start_char, end_char, quote)` — asserting in Python that `doc_text[start_char:end_char] == quote` and deterministically rejecting fabricated quotes before persistence (**505/505 live quotes verified; 13/13 injected hallucination probes rejected**).

4. **Silent Unit-Mismatched Cross-Document Contradictions:**  
   Chunk-only RAG retrieves isolated snippets and misses numeric SLA collisions expressed in incompatible units (`4 hours` vs. `15 minutes`; `7 years` vs. `90 days`).  
   **Production Fix:** Whole-packet cached context + structured `toolUse` extraction + unit normalization in [`backend/app/mcp_server.py`](./backend/app/mcp_server.py) (`_normalize_to_base_unit`) achieved **100.0% contradiction recall (84/84 planted conflicts matched)** and **100.0% Pydantic v2 schema validity (150/150 live calls)**.

---

## Production Capabilities Matrix

| Enterprise AI Platform Requirement | Concrete Implementation | Exact File & Symbol | Verified Evidence |
| --- | --- | --- | --- |
| **Multi-PDF Ingestion & Deterministic Offsets** | Multipart 2–5 PDF upload via `pypdf.PdfReader` normalizing text with reproducible character spans | [`backend/app/pdf_parser.py`](./backend/app/pdf_parser.py) (`parse_uploaded_pdfs`, `extract_pdf_bytes`) | Exact `(doc_id, start_char, end_char)` clickable UI highlights |
| **Unified Anthropic & AWS Bedrock Adapter** | Single runtime switch (`PROVIDER=anthropic\|bedrock`) for **Claude Haiku 4.5** & **Claude Sonnet 4.6** | [`backend/app/providers.py`](./backend/app/providers.py) (`AnthropicProvider`, `BedrockProvider`, `get_provider`) | **150/150** live AWS Bedrock Converse `toolUse` calls passed |
| **Multi-Turn Prompt Caching** | Static system + tool + document prefix with `cache_control: ephemeral` / `cachePoint: default` | [`backend/app/providers.py`](./backend/app/providers.py) (`BedrockProvider._converse_tool_turn`) | **−28.08%** total cost; **−51.40%** Steps 2–3; `252,746` live cacheRead tokens |
| **Resilience: Backoff & Circuit Breaker** | `tenacity` `wait_exponential_jitter` + 3-state `CircuitBreaker` on `429`/`529`/`ThrottlingException` | [`backend/app/providers.py`](./backend/app/providers.py) (`execute_with_retry`, `CircuitBreaker`) | Verified in unit tests & 150-call sustained live benchmark |
| **Resumable SSE + Postgres JSONB Checkpoints** | Stage persistence in `job_checkpoints (job_id, step_name, payload JSONB)` + instant SSE replay | [`backend/app/db.py`](./backend/app/db.py) (`save_checkpoint`, `get_checkpoints`), [`backend/app/main.py`](./backend/app/main.py) (`stream_job`) | Browser reload replays saved JSONB with **0 Claude calls (`$0.00`)** |
| **Verbatim Citation & Anti-Hallucination Gate** | Pydantic v2 `VerifiedCitation` + exact Python substring check `doc_text[start:end] == quote` | [`backend/app/verifier.py`](./backend/app/verifier.py) (`verify_citation`, `verify_workflow_claims`) | **505/505 (100%)** live quotes verified; **13/13** probes rejected |
| **MCP Document Tooling & Unit Normalization** | JSON-RPC MCP tool server (`/api/mcp/tools`, `/api/mcp`) with cross-unit SLA comparison | [`backend/app/mcp_server.py`](./backend/app/mcp_server.py) (`MCPDocumentServer`, `_normalize_to_base_unit`) | **84/84 (100%)** ground-truth SLA/retention conflicts matched |
| **Enterprise Security (`PyJWT` Auth)** | HS256 JWT issuance & bearer validation (`/api/auth/token`, `/api/auth/me`, `REQUIRE_AUTH=1`) | [`backend/app/auth.py`](./backend/app/auth.py) (`create_access_token`, `verify_access_token`) | Enforced globally when `REQUIRE_AUTH=1` |
| **Containers, Kubernetes & Cloud Deploy** | `Dockerfile`, `docker-compose.yml` (FastAPI + PG16 + Nginx), `k8s/deployment.yaml` (probes/Secrets), CloudFront + Lambda | [`docker-compose.yml`](./docker-compose.yml), [`k8s/deployment.yaml`](./k8s/deployment.yaml), [`scripts/deploy_cloudfront.sh`](./scripts/deploy_cloudfront.sh) | Live deployment at `d83yttjnjy3qg.cloudfront.net` |
| **CI/CD Regression & Artifact Gate** | 38-test 25-packet Pytest suite + `--verify-only` benchmark integrity check + React Vite build | [`.github/workflows/ci.yml`](./.github/workflows/ci.yml), [`tests/test_workflow.py`](./tests/test_workflow.py), [`tests/test_api.py`](./tests/test_api.py) | 100% pass gate on every push |

---

## Live AWS Bedrock 25-Packet Benchmark Results

Executed **live against AWS Bedrock Converse** (`us-west-2`) on **Claude Haiku 4.5** across **25 multi-document enterprise packets** (`16–40` pages each, avg `28` pages; **150 real Bedrock Converse API calls**: 3 workflow steps × 2 modes × 25 packets). Every raw live Bedrock response is archived in [`benchmarks/live_bedrock_25packets.jsonl`](./benchmarks/live_bedrock_25packets.jsonl) and aggregated in [`benchmarks/results.json`](./benchmarks/results.json).

| Live AWS Bedrock Metric | Measured Result (`benchmarks/results.json`) | Engineering Notes |
| --- | --- | --- |
| **Execution Mode & Live Calls** | **`live_aws_bedrock_converse` (`150` calls)** | 25 packets × 3 turns (`extract_obligations`, `detect_contradictions`, `compliance_audit_summary`) × uncached vs. cached (`123.44s` wall clock) |
| **Avg Cost / 3-Step Packet (Uncached → Cached)** | **`$0.028158` → `$0.020250` (`−28.08%`)** | Full 3-step workflow cost including Step 1 cache write (`1.25×` write rate) |
| **Follow-Up Turn Cost Reduction (Steps 2 & 3)** | **`−51.40%`** | Steps 2 & 3 read the warm cached document prefix at a 90% input token discount |
| **Live Bedrock Prompt Cache Tokens** | **`119,029` write → `252,746` read** | Server-reported `cacheWriteInputTokens` & `cacheReadInputTokens` via `cachePoint: {"type": "default"}` |
| **p50 Total 3-Step Latency (Uncached → Cached)** | **`11,610.0 ms` → `11,615.0 ms`** | Server-reported Bedrock `metrics.latencyMs` |
| **p95 Total 3-Step Latency (Uncached → Cached)** | **`12,885.6 ms` → `12,800.0 ms` (`−0.66%`)** | Output token generation dominates ~5K-token Haiku latency (`p95` follow-up: `8,607.2 ms` → `8,620.0 ms`) |
| **Pydantic v2 Structured Schema Pass Rate** | **`150 / 150` (`100.0%`)** | Every live Bedrock `toolUse` payload validated against strict Pydantic v2 contracts |
| **Python Verbatim Citation Verification Rate** | **`505 / 505` (`100.0%`)** | Every live Claude quote matched verbatim in `documents[doc_id].text` with exact `(start_char, end_char)` |
| **Ground-Truth Cross-Doc Contradiction Recall** | **`84 / 84` (`100.0%`)** | All planted breach-notice SLA, RTO, SEC audit retention, key-rotation & quota conflicts caught |
| **Adversarial Ungrounded Probes Rejected** | **`13 / 13` (`100.0%`)** | Injected fabricated quotes deterministically rejected by `backend/app/verifier.py` before DB write |
| **Total Live AWS Bedrock API Spend** | **`$1.210211 USD`** | Exact measured spend across all 150 live Bedrock Converse calls |

> _Benchmark API Methodology Footnote: Executed live in `us-west-2` via AWS Bedrock Converse (`model=us.anthropic.claude-haiku-4-5-20251001-v1:0`, pricing `$1.00`/MTok input, `$1.25`/MTok cache write, `$0.10`/MTok cache read, `$5.00`/MTok output; >=4,096 tokens before `cachePoint`). Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6`) is also supported via `BEDROCK_MODEL`._

---

## Key Architectural Trade-Offs (ADRs)

1. **Whole-Packet Prompt Caching vs. Chunked Vector RAG for 2–5 PDF Audits:** For 16–40 page contract bundles, vector chunking splits interacting clauses (e.g., an MSA breach SLA vs. a DPA addendum) across unrelated chunks and breaks cross-unit reconciliation. Caching the full normalized packet prefix once delivers **100.0% contradiction recall** while cutting Steps 2–3 cost by **−51.40%**.
2. **Database-Backed Stage Checkpoints (`job_checkpoints JSONB`) vs. Ephemeral In-Memory SSE Buffers:** Persisting each completed workflow stage in PostgreSQL adds minimal write latency (<5 ms) while surviving browser reloads, pod restarts, and Lambda cold starts with **$0.00 re-billing**.
3. **Deterministic Python Substring Verification vs. LLM-as-a-Judge Citation Checks:** Asserting `doc_text[start_char:end_char] == quote` in Python costs `$0.00`, executes in microseconds, and cannot be socially engineered by paraphrased model outputs.

---

## Repository Structure

```text
claude-enterprise-workflows/
├── backend/
│   ├── app/
│   │   ├── main.py                      # FastAPI API (/api/auth/*, /api/jobs/upload, /jobs/{id}/stream, /api/mcp)
│   │   ├── workflow.py                  # 4-stage checkpointed workflow orchestrator (ingesting->extracting->verifying->complete)
│   │   ├── providers.py                 # Unified Anthropic & AWS Bedrock Claude adapter + cachePoint + tenacity + CircuitBreaker
│   │   ├── pdf_parser.py                # Multi-PDF pypdf extractor with deterministic (start_char, end_char) offsets
│   │   ├── verifier.py                  # Pydantic VerifiedCitation + exact Python verbatim substring gate
│   │   ├── db.py                        # PostgreSQL JSONB + SQLite parity store (jobs, job_checkpoints, packets, audit_events)
│   │   ├── auth.py                      # HS256 PyJWT issuance & verification (REQUIRE_AUTH=1)
│   │   ├── mcp_server.py                # JSON-RPC MCP document server + cross-unit SLA normalization
│   │   ├── models.py                    # Pydantic v2 domain models & SSE event contracts
│   │   ├── sample_packets.py            # Pre-loaded multi-PDF enterprise contract bundles
│   │   └── config.py                    # Runtime settings & provider switch
│   └── lambda_handler.py                # AWS Lambda Function URL handler
├── benchmarks/
│   ├── run_benchmark.py                 # Live AWS Bedrock 25-packet prompt-caching harness + --verify-only CI mode
│   ├── live_bedrock_25packets.jsonl     # 150 raw live AWS Bedrock Converse response traces
│   └── results.json                     # Aggregated live Bedrock metrics
├── docs/
│   ├── architecture.excalidraw          # Editable Excalidraw v2 System & Data-Flow source
│   ├── architecture.svg                 # Crisp Excalidraw-style System Architecture SVG
│   ├── sequence_diagram.excalidraw      # Editable Excalidraw v2 Execution & SSE Replay source
│   └── sequence_diagram.svg             # Crisp Excalidraw-style Execution Sequence SVG
├── web/
│   ├── index.html                       # Interactive Multi-PDF Workbench, 2-tab Excalidraw viewer & benchmark explorer
│   ├── architecture.svg                 # Deployed Excalidraw System Architecture SVG
│   └── sequence_diagram.svg             # Deployed Excalidraw Execution Sequence SVG
├── k8s/
│   └── deployment.yaml                  # Kubernetes Deployment, Service, ConfigMap, Secret refs & health probes
├── tests/
│   ├── test_workflow.py                 # 25-packet regressions, prompt caching, verifier, circuit breaker & replay tests
│   └── test_api.py                      # FastAPI TestClient, pypdf upload, PyJWT auth & SSE checkpoint replay tests
├── .github/workflows/ci.yml             # GitHub Actions CI: --verify-only + 38-test pytest + React Vite build
├── ARCHITECTURE.md
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## Quick Start

### 1. Local Backend, Tests & Benchmark Artifact Verification

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Validate committed live AWS Bedrock 25-packet benchmark artifacts (offline)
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
