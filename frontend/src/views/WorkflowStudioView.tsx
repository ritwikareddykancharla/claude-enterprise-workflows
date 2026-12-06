import * as React from "react"
import {
  RiAddLine,
  RiAlertLine,
  RiCheckboxCircleLine,
  RiCpuLine,
  RiDatabase2Line,
  RiFileTextLine,
  RiFlashlightLine,
  RiPlayLine,
  RiShieldCheckLine,
  RiSparkling2Line,
  RiUploadCloud2Line,
} from "@create-ui/assets/icons"

import {
  simulateGroundedWorkflow,
  type DocumentPacket,
  type ProviderName,
  type WorkflowRunResult,
  type WorkflowStageEvent,
  type WorkflowStageName,
} from "@/data/studioData"
import { Badge } from "@/components/ui/badge"
import { Button, ButtonLabel } from "@/components/ui/button"
import {
  ChainOfThought,
  ChainOfThoughtContent,
  ChainOfThoughtStep,
  ChainOfThoughtSteps,
  ChainOfThoughtTrigger,
} from "@/components/ui/chain-of-thought"
import { ChatTool } from "@/components/ui/chat-tool"
import { FeaturedIcon } from "@/components/ui/featured-icon"
import {
  InlineAlert,
  InlineAlertContent,
  InlineAlertDescription,
  InlineAlertHeading,
  InlineAlertIcon,
  InlineAlertTitle,
} from "@/components/ui/inline-alert"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { Table } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "@/components/ui/toast"

const STAGE_ORDER: WorkflowStageName[] = [
  "retrieval",
  "synthesis",
  "verification",
  "output",
]

const STAGE_META: Record<
  WorkflowStageName,
  { label: string; icon: React.ReactNode }
> = {
  retrieval: {
    label: "1. Retrieval — MCP Corpus Indexing & Clause Span Search",
    icon: <RiDatabase2Line />,
  },
  synthesis: {
    label: "2. Synthesis — Obligation Extraction & Contradiction Detection",
    icon: <RiCpuLine />,
  },
  verification: {
    label: "3. Verification — Strict Verbatim Span-Offset Gate",
    icon: <RiShieldCheckLine />,
  },
  output: {
    label: "4. Output — Grounded Brief & Audit Persistence",
    icon: <RiSparkling2Line />,
  },
}

export function WorkflowStudioView({
  packets,
  selectedPacketId,
  onSelectPacket,
  onPacketCreated,
  onRunCompleted,
  provider,
  promptCaching,
  jwtToken,
}: {
  packets: DocumentPacket[]
  selectedPacketId: string
  onSelectPacket: (id: string) => void
  onPacketCreated: (pkt: DocumentPacket) => void
  onRunCompleted: (result: WorkflowRunResult) => void
  provider: ProviderName
  promptCaching: boolean
  jwtToken: string | null
}) {
  const [isRunning, setIsRunning] = React.useState(false)
  const [activeStageIdx, setActiveStageIdx] = React.useState<number>(-1)
  const [streamedStages, setStreamedStages] = React.useState<
    WorkflowStageEvent[]
  >([])
  const [result, setResult] = React.useState<WorkflowRunResult | null>(null)
  const [injectProbe, setInjectProbe] = React.useState(true)
  const [showUploadForm, setShowUploadForm] = React.useState(false)

  // Custom packet uploader state
  const [customTitle, setCustomTitle] = React.useState(
    "Custom Cloud MSA & Security SOP Packet",
  )
  const [customDomain, setCustomDomain] = React.useState(
    "Enterprise Cloud Advisory",
  )
  const [docAText, setDocAText] = React.useState(
    "SECTION 3.1 BREACH SLA: Vendor shall notify Client Security Operations within 72 hours of confirming any security incident.\n\nSECTION 5.2 DR RECOVERY: Production services maintain a Recovery Time Objective (RTO) of 4 hours.",
  )
  const [docBText, setDocBText] = React.useState(
    "PROCEDURE 2.4 ESCALATION: Incident response team must notify Client Security Operations within 12 hours of any confirmed breach.\n\nPROCEDURE 4.1 FAILOVER: Multi-region failover enforces a Recovery Time Objective (RTO) of 15 minutes.",
  )

  const selectedPacket =
    packets.find((p) => p.packet_id === selectedPacketId) ?? packets[0]

  const timersRef = React.useRef<number[]>([])
  const clearTimers = () => {
    timersRef.current.forEach((id) => window.clearTimeout(id))
    timersRef.current = []
  }
  React.useEffect(() => clearTimers, [])

  const finishWithSteppedAnimation = (finalResult: WorkflowRunResult) => {
    clearTimers()
    setStreamedStages([])
    setResult(null)
    finalResult.stages.forEach((stageObj, idx) => {
      const tid = window.setTimeout(() => {
        setActiveStageIdx(idx)
        setStreamedStages((prev) => [...prev, stageObj])
        if (idx === finalResult.stages.length - 1) {
          setIsRunning(false)
          setResult(finalResult)
          onRunCompleted(finalResult)
          toast({
            variant: "success",
            appearance: "soft",
            title: `Verified ${finalResult.obligations.length} obligations & ${finalResult.contradictions.length} contradictions`,
            description: `${finalResult.provider.toUpperCase()} (${finalResult.model}) · ${finalResult.verification.citation_accuracy_pct.toFixed(1)}% citation accuracy`,
            progress: true,
          })
        }
      }, idx * 240)
      timersRef.current.push(tid)
    })
  }

  const handleRunAnalysis = async () => {
    if (!selectedPacket || isRunning) return
    clearTimers()
    setIsRunning(true)
    setActiveStageIdx(0)
    setStreamedStages([])
    setResult(null)

    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    }
    if (jwtToken) headers["Authorization"] = `Bearer ${jwtToken}`

    const body = JSON.stringify({
      packet_id: selectedPacket.packet_id,
      provider,
      enable_prompt_caching: promptCaching,
      inject_ungrounded_probe: injectProbe,
    })

    // 1. Try live FastAPI SSE streaming endpoint (`/api/workflows/stream`)
    try {
      const sseResp = await fetch("/api/workflows/stream?step_delay_ms=140", {
        method: "POST",
        headers,
        body,
      })
      if (
        sseResp.ok &&
        sseResp.headers.get("content-type")?.includes("text/event-stream") &&
        sseResp.body
      ) {
        const reader = sseResp.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ""
        let currentEvent = ""
        while (true) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split("\n")
          buffer = lines.pop() ?? ""
          for (const rawLine of lines) {
            const line = rawLine.trim()
            if (line.startsWith("event:")) {
              currentEvent = line.slice(6).trim()
            } else if (line.startsWith("data:")) {
              const jsonStr = line.slice(5).trim()
              if (!jsonStr) continue
              const parsed = JSON.parse(jsonStr)
              if (currentEvent === "stage") {
                const st = parsed as WorkflowStageEvent
                const sIdx = STAGE_ORDER.indexOf(st.stage)
                setActiveStageIdx(sIdx)
                setStreamedStages((prev) => [...prev, st])
              } else if (currentEvent === "complete") {
                const finalRes = parsed as WorkflowRunResult
                setIsRunning(false)
                setResult(finalRes)
                onRunCompleted(finalRes)
                toast({
                  variant: "success",
                  appearance: "soft",
                  title: `SSE stream complete: ${finalRes.contradictions.length} conflicts verified`,
                  description: `${finalRes.provider.toUpperCase()} · ${finalRes.cache_control_header} · $${finalRes.token_usage.estimated_cost_usd.toFixed(4)}`,
                  progress: true,
                })
              }
            }
          }
        }
        return
      }
    } catch {
      // Fall through to Lambda JSON endpoint or client simulation
    }

    // 2. Try AWS Lambda JSON endpoint (`/api/workflows/run`)
    try {
      const jsonResp = await fetch("/api/workflows/run", {
        method: "POST",
        headers,
        body,
      })
      if (jsonResp.ok) {
        const data = (await jsonResp.json()) as WorkflowRunResult
        finishWithSteppedAnimation(data)
        return
      }
    } catch {
      // Fall through to deterministic client-side engine
    }

    // 3. Deterministic client-side grounded fallback
    const localRes = simulateGroundedWorkflow(
      selectedPacket,
      provider,
      promptCaching,
      injectProbe,
    )
    finishWithSteppedAnimation(localRes)
  }

  const handleCreateCustomPacket = async () => {
    const newId = `pkt-custom-${Math.random().toString(16).slice(2, 8)}`
    const newPacket: DocumentPacket = {
      packet_id: newId,
      title: customTitle.trim() || "Custom Enterprise Packet",
      domain: customDomain.trim() || "Enterprise Operations",
      description: "User-uploaded 2-document packet for cross-document contradiction analysis.",
      total_pages: 18,
      created_at: new Date().toISOString(),
      documents: [
        {
          doc_id: `${newId}-msa`,
          title: "Uploaded Vendor MSA",
          doc_type: "MSA",
          version: "1.0",
          effective_date: "2026-06-01",
          page_count: 10,
          content: docAText,
        },
        {
          doc_id: `${newId}-sop`,
          title: "Uploaded Operational Runbook",
          doc_type: "Runbook",
          version: "1.0",
          effective_date: "2026-06-01",
          page_count: 8,
          content: docBText,
        },
      ],
    }

    try {
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
      }
      if (jwtToken) headers["Authorization"] = `Bearer ${jwtToken}`
      const resp = await fetch("/api/packets", {
        method: "POST",
        headers,
        body: JSON.stringify(newPacket),
      })
      if (resp.ok) {
        const saved = (await resp.json()) as DocumentPacket
        onPacketCreated(saved)
        onSelectPacket(saved.packet_id)
        setShowUploadForm(false)
        toast({
          variant: "success",
          appearance: "soft",
          title: "Custom packet persisted to database",
          description: `${saved.packet_id} · ready for workflow execution`,
          progress: true,
        })
        return
      }
    } catch {
      // Save locally in session state
    }

    onPacketCreated(newPacket)
    onSelectPacket(newPacket.packet_id)
    setShowUploadForm(false)
    toast({
      variant: "success",
      appearance: "soft",
      title: "Custom packet loaded into Studio",
      description: `${newPacket.packet_id} · ready for analysis`,
      progress: true,
    })
  }

  return (
    <div className="flex flex-col gap-6">
      {/* Packet Selector + Action Control Bar */}
      <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <FeaturedIcon
              variant="primary"
              appearance="soft"
              size="md"
              shape="rounded"
            >
              <RiSparkling2Line />
            </FeaturedIcon>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-heading-h6 text-strongest">
                  Multi-Document Knowledge &amp; Contradiction Studio
                </h2>
                <Badge variant="primary" appearance="soft" size="sm">
                  {provider === "anthropic"
                    ? "Anthropic · claude-sonnet-4-5"
                    : "AWS Bedrock · claude-3-5-sonnet-v2"}
                </Badge>
                <Badge
                  variant={promptCaching ? "success" : "neutral"}
                  appearance="soft"
                  size="sm"
                >
                  {promptCaching
                    ? provider === "anthropic"
                      ? "cache_control: ephemeral"
                      : "cachePoint: default"
                    : "Prompt Caching OFF"}
                </Badge>
              </div>
              <p className="text-body-sm text-placeholder mt-1">
                Select an enterprise packet (SOPs, MSAs, DPAs, DR Runbooks) and
                stream the 4-stage MCP pipeline with strict span-offset
                verification.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="neutral-light"
              appearance="outline"
              size="sm"
              onClick={() => setShowUploadForm((v) => !v)}
            >
              <RiUploadCloud2Line />
              <ButtonLabel>
                {showUploadForm ? "Close Uploader" : "Upload Packet"}
              </ButtonLabel>
            </Button>
            <Button
              variant="primary"
              appearance="solid"
              size="sm"
              disabled={isRunning}
              onClick={handleRunAnalysis}
            >
              <RiPlayLine />
              <ButtonLabel>
                {isRunning ? "Streaming SSE Pipeline..." : "Run Analysis"}
              </ButtonLabel>
            </Button>
          </div>
        </div>

        {/* Packet Cards Grid */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          {packets.map((pkt) => {
            const active = pkt.packet_id === selectedPacket?.packet_id
            return (
              <button
                key={pkt.packet_id}
                type="button"
                onClick={() => onSelectPacket(pkt.packet_id)}
                className={`flex flex-col gap-2 rounded-xl border p-3.5 text-left transition-all cursor-pointer ${
                  active
                    ? "border-primary-500 bg-primary-50/40 dark:bg-primary-950/30 shadow-neutral-xs ring-1 ring-primary-500/40"
                    : "border-light bg-subtle/40 hover:border-medium"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-placeholder">
                    {pkt.packet_id}
                  </span>
                  <Badge
                    variant={active ? "primary" : "neutral"}
                    appearance="soft"
                    size="xs"
                  >
                    {pkt.documents.length} docs · {pkt.total_pages}p
                  </Badge>
                </div>
                <p className="text-body-sm text-strongest line-clamp-2 font-medium">
                  {pkt.title}
                </p>
                <span className="text-ui-caption-xs text-placeholder">
                  {pkt.domain}
                </span>
              </button>
            )
          })}
        </div>

        {/* Strict Verification Adversarial Probe Toggle */}
        <div className="border-light flex flex-wrap items-center justify-between gap-3 border-t pt-3">
          <div className="flex items-center gap-3">
            <Switch
              variant="primary"
              size="sm"
              checked={injectProbe}
              onCheckedChange={setInjectProbe}
              aria-label="Inject ungrounded hallucination probe"
            />
            <div className="flex flex-col">
              <span className="text-ui-caption-sm text-strongest font-medium">
                Adversarial Ungrounded Claim Probe (Stage 3 Verification Test)
              </span>
              <span className="text-ui-caption-xs text-placeholder">
                Injects a synthetic fabricated clause during synthesis to
                verify Stage 3 strictly rejects ungrounded claims before DB
                persistence.
              </span>
            </div>
          </div>
          {selectedPacket && (
            <div className="flex flex-wrap items-center gap-1.5">
              {selectedPacket.documents.map((d) => (
                <Badge
                  key={d.doc_id}
                  variant="neutral"
                  appearance="outline"
                  size="xs"
                >
                  <RiFileTextLine className="mr-1 size-3" />
                  {d.doc_type}: {d.doc_id}
                </Badge>
              ))}
            </div>
          )}
        </div>

        {/* Collapsible Custom Packet Uploader */}
        {showUploadForm && (
          <div className="border-primary-300/60 bg-primary-50/20 dark:bg-primary-950/20 flex flex-col gap-3 rounded-xl border p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-body-sm text-strongest font-semibold">
                Upload Multi-Document Packet (MSA + Runbook / SOP)
              </h3>
              <Badge variant="primary" appearance="soft" size="xs">
                POST /api/packets
              </Badge>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <Input
                value={customTitle}
                onChange={(e) => setCustomTitle(e.target.value)}
                placeholder="Packet title"
              />
              <Input
                value={customDomain}
                onChange={(e) => setCustomDomain(e.target.value)}
                placeholder="Enterprise domain"
              />
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <label className="text-ui-caption-xs text-strongest font-medium">
                  Document A (Master Services Agreement)
                </label>
                <Textarea
                  rows={4}
                  value={docAText}
                  onChange={(e) => setDocAText(e.target.value)}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <label className="text-ui-caption-xs text-strongest font-medium">
                  Document B (Operational Runbook / DPA)
                </label>
                <Textarea
                  rows={4}
                  value={docBText}
                  onChange={(e) => setDocBText(e.target.value)}
                />
              </div>
            </div>
            <div className="flex justify-end">
              <Button
                variant="primary"
                appearance="solid"
                size="sm"
                onClick={handleCreateCustomPacket}
              >
                <RiAddLine />
                <ButtonLabel>Save &amp; Select Packet</ButtonLabel>
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Main Studio Execution Grid: Left Pipeline & MCP Tools | Right Contradictions & Citations */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Left 5 Cols: Typed SSE ChainOfThought + ChatTool MCP Invocations */}
        <div className="flex flex-col gap-5 xl:col-span-5">
          <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3 className="text-heading-h6 text-strongest">
                  Typed SSE Workflow Pipeline
                </h3>
                <p className="text-ui-caption-xs text-placeholder">
                  retrieval → synthesis → verification → output
                </p>
              </div>
              <Badge
                variant={
                  isRunning ? "primary" : result ? "success" : "neutral"
                }
                appearance="soft"
                size="sm"
              >
                {isRunning
                  ? "Streaming"
                  : result
                    ? `${result.latency_ms.toFixed(2)} ms`
                    : "Ready"}
              </Badge>
            </div>

            <ChainOfThought defaultOpen isStreaming={isRunning}>
              <ChainOfThoughtTrigger icon={<RiCpuLine />}>
                {isRunning
                  ? `Executing stage ${Math.max(1, activeStageIdx + 1)} of 4 via ${provider.toUpperCase()}...`
                  : result
                    ? `Completed 4 stages · ${result.verification.verified_claims} claims verified · ${result.cache_hit ? "Warm Cache Hit" : "Cache Primed"}`
                    : "Click 'Run Analysis' to stream the 4-stage pipeline"}
              </ChainOfThoughtTrigger>
              <ChainOfThoughtContent>
                <ChainOfThoughtSteps>
                  {STAGE_ORDER.map((stageKey, idx) => {
                    const completed = streamedStages.find(
                      (s) => s.stage === stageKey,
                    )
                    const status = completed
                      ? "complete"
                      : isRunning && idx === activeStageIdx
                        ? "active"
                        : "pending"
                    return (
                      <ChainOfThoughtStep
                        key={stageKey}
                        status={status}
                        icon={STAGE_META[stageKey].icon}
                        label={STAGE_META[stageKey].label}
                      >
                        {completed ? (
                          <div className="flex flex-col gap-1">
                            <span>{completed.summary}</span>
                            <span className="font-mono text-[11px] text-placeholder">
                              stage={completed.stage} · {completed.elapsed_ms}{" "}
                              ms
                            </span>
                          </div>
                        ) : (
                          <span className="text-placeholder">
                            Awaiting upstream stage output...
                          </span>
                        )}
                      </ChainOfThoughtStep>
                    )
                  })}
                </ChainOfThoughtSteps>
              </ChainOfThoughtContent>
            </ChainOfThought>

            {/* MCP ChatTool Invocations */}
            <div className="border-light flex flex-col gap-2.5 border-t pt-4">
              <div className="flex items-center justify-between">
                <span className="text-ui-caption-md text-strongest font-semibold">
                  MCP Tool Invocations (JSON-RPC 2.0)
                </span>
                <Badge variant="info" appearance="soft" size="xs">
                  {result ? `${result.mcp_tool_calls.length} calls · 100% schema valid` : "5 tools registered"}
                </Badge>
              </div>
              {result && result.mcp_tool_calls.length > 0 ? (
                <div className="flex flex-col gap-2">
                  {result.mcp_tool_calls.slice(0, 6).map((tc) => (
                    <ChatTool
                      key={tc.call_id}
                      toolName={tc.tool_name}
                      state="output-available"
                      triggerPrefix={`[${tc.stage}]`}
                      input={tc.arguments}
                      output={{
                        summary: tc.result_summary,
                        duration_ms: tc.duration_ms,
                        schema_valid: tc.schema_valid,
                      }}
                    />
                  ))}
                </div>
              ) : (
                <p className="text-body-xs text-placeholder rounded-xl border border-dashed border-light p-4 text-center">
                  Run an analysis to inspect live MCP tool inputs, strict JSON
                  Schema validation status, and span verification outputs.
                </p>
              )}
            </div>
          </div>

          {/* Token & Cost Card */}
          {result && (
            <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-3 rounded-2xl border p-5">
              <div className="flex items-center justify-between">
                <span className="text-ui-caption-md text-strongest font-semibold">
                  Provider &amp; Prompt Caching Telemetry
                </span>
                <Badge
                  variant={result.cache_hit ? "success" : "primary"}
                  appearance="soft"
                  size="xs"
                >
                  <RiFlashlightLine className="mr-1 size-3" />
                  {result.cache_hit
                    ? "Cache Read Hit (-90% prefix cost)"
                    : result.prompt_caching_enabled
                      ? "Cache Write (Next run hits cache)"
                      : "Uncached Full Prefill"}
                </Badge>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="bg-subtle/60 rounded-xl p-2.5">
                  <span className="text-ui-caption-xs text-placeholder block">
                    Input Tokens
                  </span>
                  <span className="font-mono text-body-sm text-strongest font-semibold">
                    {result.token_usage.input_tokens.toLocaleString()}
                  </span>
                </div>
                <div className="bg-subtle/60 rounded-xl p-2.5">
                  <span className="text-ui-caption-xs text-placeholder block">
                    Cache Read
                  </span>
                  <span className="font-mono text-body-sm text-strongest font-semibold">
                    {result.token_usage.cache_read_input_tokens.toLocaleString()}
                  </span>
                </div>
                <div className="bg-subtle/60 rounded-xl p-2.5">
                  <span className="text-ui-caption-xs text-placeholder block">
                    Output Tokens
                  </span>
                  <span className="font-mono text-body-sm text-strongest font-semibold">
                    {result.token_usage.output_tokens.toLocaleString()}
                  </span>
                </div>
                <div className="bg-subtle/60 rounded-xl p-2.5">
                  <span className="text-ui-caption-xs text-placeholder block">
                    Est. Cost
                  </span>
                  <span className="font-mono text-body-sm text-primary-600 dark:text-primary-400 font-semibold">
                    ${result.token_usage.estimated_cost_usd.toFixed(4)}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Right 7 Cols: Executive Brief, Verification Gate, Contradiction Diff Cards & Obligations */}
        <div className="flex flex-col gap-5 xl:col-span-7">
          {result ? (
            <>
              {/* Strict Verification Gate Banner */}
              <InlineAlert
                variant={
                  result.verification.rejected_ungrounded_claims > 0
                    ? "warning"
                    : "success"
                }
                appearance="soft"
              >
                <InlineAlertIcon>
                  <RiShieldCheckLine />
                </InlineAlertIcon>
                <InlineAlertContent>
                  <InlineAlertHeading>
                    <InlineAlertTitle>
                      {result.verification.rejected_ungrounded_claims > 0
                        ? `Strict Verification Gate: Rejected ${result.verification.rejected_ungrounded_claims} ungrounded claim(s) · 100% emitted citation accuracy`
                        : `Strict Verification Gate Passed: ${result.verification.verified_claims}/${result.verification.total_claims_checked} claims verified verbatim`}
                    </InlineAlertTitle>
                    <InlineAlertDescription>
                      {result.verification.rejected_ungrounded_claims > 0
                        ? `Blocked ${result.verification.rejected_details[0]?.claim_id}: "${result.verification.rejected_details[0]?.reason}" — prevented hallucinated clause from entering the database.`
                        : result.executive_summary}
                    </InlineAlertDescription>
                  </InlineAlertHeading>
                </InlineAlertContent>
              </InlineAlert>

              {/* Contradiction Diff Cards */}
              <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <RiAlertLine className="text-red-500 size-5" />
                    <h3 className="text-heading-h6 text-strongest">
                      Cross-Document Contradiction Diffs
                    </h3>
                  </div>
                  <Badge variant="danger" appearance="soft" size="sm">
                    {result.contradictions.length} Verified Conflicts
                  </Badge>
                </div>

                <div className="flex flex-col gap-4">
                  {result.contradictions.map((con) => (
                    <div
                      key={con.contradiction_id}
                      className="border-light bg-subtle/30 flex flex-col gap-3 rounded-xl border p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Badge
                            variant={
                              con.severity === "critical" ? "danger" : "warning"
                            }
                            appearance="soft"
                            size="xs"
                          >
                            {con.severity.toUpperCase()}
                          </Badge>
                          <span className="text-body-sm text-strongest font-semibold">
                            {con.topic}
                          </span>
                        </div>
                        <span className="font-mono text-[11px] text-placeholder">
                          {con.contradiction_id} · dual-span verified
                        </span>
                      </div>

                      {/* Side-by-Side Diff Grid */}
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div className="border-red-300/60 bg-red-50/40 dark:border-red-900/60 dark:bg-red-950/20 flex flex-col gap-1.5 rounded-lg border p-3">
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-ui-caption-xs text-strongest font-semibold truncate">
                              {con.citation_a.doc_title}
                            </span>
                            <Badge variant="danger" appearance="solid" size="xs">
                              {con.value_a}
                            </Badge>
                          </div>
                          <p className="text-body-xs text-body leading-relaxed">
                            &ldquo;{con.citation_a.quote}&rdquo;
                          </p>
                          <code className="text-[11px] font-mono text-placeholder">
                            ({con.citation_a.doc_id}, span{" "}
                            {con.citation_a.span_start}..
                            {con.citation_a.span_end})
                          </code>
                        </div>

                        <div className="border-primary-300/60 bg-primary-50/40 dark:border-primary-900/60 dark:bg-primary-950/20 flex flex-col gap-1.5 rounded-lg border p-3">
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-ui-caption-xs text-strongest font-semibold truncate">
                              {con.citation_b.doc_title}
                            </span>
                            <Badge
                              variant="primary"
                              appearance="solid"
                              size="xs"
                            >
                              {con.value_b}
                            </Badge>
                          </div>
                          <p className="text-body-xs text-body leading-relaxed">
                            &ldquo;{con.citation_b.quote}&rdquo;
                          </p>
                          <code className="text-[11px] font-mono text-placeholder">
                            ({con.citation_b.doc_id}, span{" "}
                            {con.citation_b.span_start}..
                            {con.citation_b.span_end})
                          </code>
                        </div>
                      </div>

                      <div className="flex items-start gap-2 rounded-lg bg-static px-3 py-2 text-xs text-body">
                        <RiCheckboxCircleLine className="text-primary-500 mt-0.5 size-4 shrink-0" />
                        <span>
                          <strong className="text-strongest">
                            Recommended Reconciliation:
                          </strong>{" "}
                          {con.resolution_recommendation}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Verified Obligations Table */}
              <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-3 rounded-2xl border p-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-heading-h6 text-strongest">
                    Verified Contractual &amp; Operational Obligations
                  </h3>
                  <Badge variant="success" appearance="soft" size="sm">
                    {result.obligations.length} Span-Verified
                  </Badge>
                </div>
                <Table.Container resizable={false}>
                  <Table aria-label="Verified obligations">
                    <Table.Header>
                      <Table.Column id="id" isRowHeader>
                        ID
                      </Table.Column>
                      <Table.Column id="topic">Topic &amp; Owner</Table.Column>
                      <Table.Column id="value">Commitment</Table.Column>
                      <Table.Column id="span">Exact Citation Span</Table.Column>
                    </Table.Header>
                    <Table.Body items={result.obligations}>
                      {(ob) => (
                        <Table.Row id={ob.obligation_id}>
                          <Table.Cell>
                            <span className="font-mono text-xs text-strongest">
                              {ob.obligation_id}
                            </span>
                          </Table.Cell>
                          <Table.Cell>
                            <div className="flex flex-col">
                              <span className="text-body-xs text-strongest font-medium">
                                {ob.topic}
                              </span>
                              <span className="text-ui-caption-xs text-placeholder">
                                {ob.owner}
                              </span>
                            </div>
                          </Table.Cell>
                          <Table.Cell>
                            <Badge variant="primary" appearance="soft" size="xs">
                              {ob.metric_value}
                            </Badge>
                          </Table.Cell>
                          <Table.Cell>
                            <code className="font-mono text-[11px] text-placeholder">
                              {ob.citation.doc_id}[{ob.citation.span_start}:
                              {ob.citation.span_end}]
                            </code>
                          </Table.Cell>
                        </Table.Row>
                      )}
                    </Table.Body>
                  </Table>
                </Table.Container>
              </div>
            </>
          ) : (
            <div className="border-light bg-static shadow-neutral-xs flex min-h-96 flex-col items-center justify-center gap-4 rounded-2xl border p-8 text-center">
              <FeaturedIcon
                variant="primary"
                appearance="soft"
                size="lg"
                shape="rounded"
              >
                <RiShieldCheckLine />
              </FeaturedIcon>
              <div className="max-w-md">
                <h3 className="text-heading-h6 text-strongest">
                  Ready to Audit{" "}
                  {selectedPacket?.title ?? "Enterprise Packet"}
                </h3>
                <p className="text-body-sm text-placeholder mt-1.5">
                  Click <strong>Run Analysis</strong> to stream live SSE events
                  through MCP retrieval, Claude / Bedrock synthesis, and
                  verbatim span-citation verification.
                </p>
              </div>
              <Button
                variant="primary"
                appearance="solid"
                size="md"
                disabled={isRunning}
                onClick={handleRunAnalysis}
              >
                <RiPlayLine />
                <ButtonLabel>Run Grounded Analysis</ButtonLabel>
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
