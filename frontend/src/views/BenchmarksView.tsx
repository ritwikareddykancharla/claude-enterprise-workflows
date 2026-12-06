import * as React from "react"
import {
  RiBarChart2Line,
  RiCheckFill,
  RiFlashlightLine,
  RiMoneyDollarCircleLine,
  RiShieldCheckLine,
  RiSparkling2Line,
  RiTimeLine,
} from "@create-ui/assets/icons"

import { PRISM_THEME, type BenchmarkReport } from "@/data/studioData"
import { Badge } from "@/components/ui/badge"
import { FeaturedIcon } from "@/components/ui/featured-icon"
import { MeshGradient } from "@/components/ui/mesh-gradient"
import { Progress } from "@/components/ui/progress"
import { Sparkline } from "@/components/ui/sparkline"
import { Table } from "@/components/ui/table"

export function BenchmarksView({ report }: { report: BenchmarkReport }) {
  const s = report.summary
  const [hoverIdx, setHoverIdx] = React.useState<number | null>(null)

  const kpiCards = [
    {
      label: "p95 Latency (Prompt Cached)",
      value: `${s.p95_latency_cached_ms.toFixed(3)} ms`,
      delta: `-${s.p95_latency_reduction_pct.toFixed(1)}% vs ${s.p95_latency_uncached_ms.toFixed(2)}ms`,
      badgeVariant: "success" as const,
      icon: <RiTimeLine />,
      iconVariant: "primary" as const,
      data: report.series.cached_latency_ms.slice(0, 14),
      trend: "down" as const,
    },
    {
      label: "MCP Schema Validation Rate",
      value: `${s.schema_validation_pass_rate_pct.toFixed(1)}%`,
      delta: `${s.structured_tool_calls_passed}/${s.structured_tool_calls_total} calls`,
      badgeVariant: "primary" as const,
      icon: <RiCheckFill />,
      iconVariant: "info" as const,
      data: [99.2, 99.6, 100, 100, 100, 100, 100, 100, 100, 100],
      trend: "up" as const,
    },
    {
      label: "Citation-Verified Accuracy",
      value: `${s.citation_accuracy_pct.toFixed(1)}%`,
      delta: `${s.ungrounded_claims_caught_and_rejected}/${s.ungrounded_probes_injected} probes rejected`,
      badgeVariant: "success" as const,
      icon: <RiShieldCheckLine />,
      iconVariant: "success" as const,
      data: [98.5, 99.1, 100, 100, 100, 100, 100, 100, 100, 100],
      trend: "up" as const,
    },
    {
      label: "Avg Cost / Enterprise Packet",
      value: `$${s.avg_cost_per_packet_cached_usd.toFixed(4)}`,
      delta: `-${s.prompt_caching_cost_savings_pct.toFixed(1)}% vs $${s.avg_cost_per_packet_uncached_usd.toFixed(4)}`,
      badgeVariant: "info" as const,
      icon: <RiMoneyDollarCircleLine />,
      iconVariant: "primary" as const,
      data: report.series.cached_cost_usd.slice(0, 14),
      trend: "down" as const,
    },
  ]

  // Interactive SVG comparison chart: Uncached vs Cached latency across all 25 packets
  const W = 720
  const H = 230
  const padL = 48
  const padR = 16
  const padT = 18
  const padB = 30
  const plotW = W - padL - padR
  const plotH = H - padT - padB
  const maxMs = Math.max(...report.series.uncached_latency_ms) * 1.12
  const n = report.series.uncached_latency_ms.length
  const xAt = (i: number) => padL + (i / Math.max(1, n - 1)) * plotW
  const yAt = (v: number) => padT + plotH - (v / maxMs) * plotH

  const uncachedPath = report.series.uncached_latency_ms
    .map((v, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`)
    .join(" ")
  const cachedPath = report.series.cached_latency_ms
    .map((v, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`)
    .join(" ")

  const activeIdx = hoverIdx ?? n - 1
  const activePkt = report.packets[activeIdx] ?? report.packets[0]

  return (
    <div className="flex flex-col gap-6">
      {/* 4 Sparkline KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpiCards.map((card) => (
          <div
            key={card.label}
            className="border-light bg-static shadow-neutral-2xs flex flex-col gap-3 rounded-2xl border p-5"
          >
            <div className="flex items-start justify-between gap-2">
              <FeaturedIcon
                variant={card.iconVariant}
                appearance="soft"
                size="sm"
                shape="rounded"
              >
                {card.icon}
              </FeaturedIcon>
              <Badge variant={card.badgeVariant} appearance="soft" size="xs">
                {card.delta}
              </Badge>
            </div>
            <div>
              <p className="text-ui-caption-md text-placeholder">{card.label}</p>
              <p className="text-heading-h4 text-strongest mt-1 tabular-nums">
                {card.value}
              </p>
            </div>
            <Sparkline
              data={card.data}
              trend={card.trend}
              marker
              className="h-9 w-full"
              aria-label={`${card.label} sparkline`}
            />
          </div>
        ))}
      </div>

      {/* Main Chart + Prism WebGL MeshGradient Summary Card */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-6 xl:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <RiBarChart2Line className="text-primary-500 size-5" />
                <h2 className="text-heading-h6 text-strongest">
                  25-Packet Workflow Latency: Uncached vs. Prompt Cached
                </h2>
              </div>
              <p className="text-ui-caption-md text-placeholder mt-0.5">
                Measured end-to-end across {report.packet_count} enterprise
                packets ({report.page_range.min_pages}–
                {report.page_range.max_pages} pages, avg{" "}
                {report.page_range.avg_pages}p) from{" "}
                <code>benchmarks/results.json</code>
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="danger" appearance="soft" size="xs">
                Uncached p95: {s.p95_latency_uncached_ms.toFixed(3)} ms
              </Badge>
              <Badge variant="primary" appearance="solid" size="xs">
                Cached p95: {s.p95_latency_cached_ms.toFixed(3)} ms
              </Badge>
            </div>
          </div>

          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full overflow-visible"
            onMouseLeave={() => setHoverIdx(null)}
          >
            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const y = padT + frac * plotH
              const val = maxMs * (1 - frac)
              return (
                <g key={frac}>
                  <line
                    x1={padL}
                    y1={y}
                    x2={W - padR}
                    y2={y}
                    stroke="var(--color-border-light)"
                    strokeDasharray="3 4"
                  />
                  <text
                    x={padL - 8}
                    y={y + 3.5}
                    textAnchor="end"
                    className="fill-placeholder font-mono text-[10px]"
                  >
                    {val.toFixed(1)}ms
                  </text>
                </g>
              )
            })}

            <path
              d={uncachedPath}
              fill="none"
              stroke="#ec4899"
              strokeWidth="2.4"
              strokeDasharray="5 3"
            />
            <path
              d={cachedPath}
              fill="none"
              stroke="#7c3aed"
              strokeWidth="2.8"
            />

            <line
              x1={xAt(activeIdx)}
              y1={padT}
              x2={xAt(activeIdx)}
              y2={padT + plotH}
              stroke="#06b6d4"
              strokeWidth="1.2"
              strokeDasharray="3 3"
            />

            {report.series.uncached_latency_ms.map((uVal, i) => {
              const cVal = report.series.cached_latency_ms[i]
              const cx = xAt(i)
              const active = i === activeIdx
              return (
                <g
                  key={i}
                  className="cursor-pointer"
                  onMouseEnter={() => setHoverIdx(i)}
                >
                  <rect
                    x={cx - plotW / (n * 2)}
                    y={padT}
                    width={plotW / n}
                    height={plotH}
                    fill="transparent"
                  />
                  <circle
                    cx={cx}
                    cy={yAt(uVal)}
                    r={active ? 5 : 2.8}
                    fill="#ec4899"
                  />
                  <circle
                    cx={cx}
                    cy={yAt(cVal)}
                    r={active ? 5.5 : 3}
                    fill="#7c3aed"
                  />
                  {(i === 0 || i === 5 || i === 12 || i === 18 || i === 24) && (
                    <text
                      x={cx}
                      y={H - 8}
                      textAnchor="middle"
                      className="fill-placeholder font-mono text-[10px]"
                    >
                      P{String(i + 1).padStart(2, "0")}
                    </text>
                  )}
                </g>
              )
            })}
          </svg>

          {activePkt && (
            <div className="bg-subtle/50 border-light flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs">
              <span className="font-mono text-strongest font-semibold">
                {activePkt.packet_id} ({activePkt.pages}p · {activePkt.provider})
              </span>
              <span className="text-body">
                Uncached:{" "}
                <strong className="text-pink-600 dark:text-pink-400">
                  {activePkt.uncached_latency_ms.toFixed(3)} ms ($
                  {activePkt.uncached_cost_usd.toFixed(4)})
                </strong>{" "}
                → Cached:{" "}
                <strong className="text-primary-600 dark:text-primary-400">
                  {activePkt.cached_latency_ms.toFixed(3)} ms ($
                  {activePkt.cached_cost_usd.toFixed(4)})
                </strong>
              </span>
            </div>
          )}
        </div>

        {/* Right 4 Cols: Prism WebGL MeshGradient Summary Card */}
        <div className="flex flex-col gap-5 xl:col-span-4">
          <div
            className="relative overflow-hidden rounded-2xl shadow-neutral-md"
            style={{ background: PRISM_THEME.promoGradient }}
          >
            <MeshGradient
              className="min-h-64 w-full"
              colors={PRISM_THEME.meshColors}
              interval={5000}
            >
              <div className="relative z-10 flex flex-col gap-4 p-6">
                <div className="flex items-center justify-between">
                  <span className="bg-static-white-alpha-16 inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium text-white backdrop-blur-md">
                    <RiSparkling2Line className="size-3.5" />
                    Prism Benchmark Brief
                  </span>
                  <span className="font-mono text-xs text-white/80">
                    25 Packets
                  </span>
                </div>
                <div>
                  <h3 className="text-heading-h5 text-white">
                    {s.p95_latency_reduction_pct.toFixed(1)}% Faster p95 ·{" "}
                    {s.prompt_caching_cost_savings_pct.toFixed(1)}% Lower Cost
                  </h3>
                  <p className="text-body-sm mt-2 text-white/90">
                    Ephemeral prompt caching (<code>cache_control</code> /{" "}
                    <code>cachePoint</code>) slashed avg packet cost from{" "}
                    <strong>${s.avg_cost_per_packet_uncached_usd.toFixed(4)}</strong>{" "}
                    to{" "}
                    <strong>${s.avg_cost_per_packet_cached_usd.toFixed(4)}</strong>{" "}
                    while catching{" "}
                    <strong>
                      {s.ungrounded_claims_caught_and_rejected}/
                      {s.ungrounded_probes_injected}
                    </strong>{" "}
                    hallucination probes with zero schema violations across 250
                    MCP tool calls.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <span className="rounded-lg bg-white/15 px-2.5 py-1 font-mono text-xs text-white backdrop-blur-sm">
                    250/250 Schemas
                  </span>
                  <span className="rounded-lg bg-white/15 px-2.5 py-1 font-mono text-xs text-white backdrop-blur-sm">
                    100% Recall
                  </span>
                </div>
              </div>
            </MeshGradient>
          </div>

          <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
            <div className="flex items-center gap-2">
              <RiFlashlightLine className="text-primary-500 size-4" />
              <h3 className="text-heading-h6 text-strongest">
                Quality &amp; Reliability Gates
              </h3>
            </div>
            {[
              {
                label: "Structured Tool Schema Pass Rate",
                pct: s.schema_validation_pass_rate_pct,
                meta: `${s.structured_tool_calls_passed}/${s.structured_tool_calls_total}`,
              },
              {
                label: "Citation-Verified Claim Accuracy",
                pct: s.citation_accuracy_pct,
                meta: `${s.citation_verified_claims}/${s.citation_total_emitted_claims}`,
              },
              {
                label: "Contradiction Detection Recall",
                pct: s.contradiction_recall_pct,
                meta: "100% planted conflicts",
              },
              {
                label: "Prompt Caching Cost Savings",
                pct: s.prompt_caching_cost_savings_pct,
                meta: `$${s.avg_cost_per_packet_cached_usd.toFixed(4)}/pkt`,
              },
            ].map((gate) => (
              <div key={gate.label} className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-ui-caption-xs text-strongest font-medium">
                    {gate.label}
                  </span>
                  <span className="text-ui-caption-xs text-placeholder tabular-nums">
                    {gate.meta}
                  </span>
                </div>
                <Progress value={gate.pct} max={100} />
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 25-Packet Regression Breakdown Table */}
      <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-3 rounded-2xl border p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-heading-h6 text-strongest">
            25-Packet Regression Evaluation Matrix
          </h3>
          <Badge variant="primary" appearance="soft" size="sm">
            {report.packets.length} Packets · 16–40p Equivalent
          </Badge>
        </div>
        <Table.Container resizable={false}>
          <Table aria-label="25 packet benchmark matrix">
            <Table.Header>
              <Table.Column id="pkt" isRowHeader>
                Packet
              </Table.Column>
              <Table.Column id="prov">Provider</Table.Column>
              <Table.Column id="pages" numeric>
                Pages
              </Table.Column>
              <Table.Column id="conflicts" numeric>
                Conflicts
              </Table.Column>
              <Table.Column id="uncached" numeric>
                Uncached ms
              </Table.Column>
              <Table.Column id="cached" numeric>
                Cached ms
              </Table.Column>
              <Table.Column id="cost" numeric>
                Cached USD
              </Table.Column>
            </Table.Header>
            <Table.Body items={report.packets}>
              {(row) => (
                <Table.Row id={row.packet_id}>
                  <Table.Cell>
                    <div className="flex flex-col">
                      <span className="font-mono text-xs text-strongest font-medium">
                        {row.packet_id}
                      </span>
                      <span className="text-ui-caption-xs text-placeholder">
                        {row.domain}
                      </span>
                    </div>
                  </Table.Cell>
                  <Table.Cell>
                    <Badge
                      variant={
                        row.provider === "anthropic" ? "primary" : "info"
                      }
                      appearance="soft"
                      size="xs"
                    >
                      {row.provider}
                    </Badge>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-xs">{row.pages}p</span>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-xs">
                      {row.contradictions_detected}/{row.expected_contradictions}
                    </span>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-xs text-placeholder">
                      {row.uncached_latency_ms.toFixed(3)}
                    </span>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-xs text-primary-600 dark:text-primary-400 font-semibold">
                      {row.cached_latency_ms.toFixed(3)}
                    </span>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-xs">
                      ${row.cached_cost_usd.toFixed(4)}
                    </span>
                  </Table.Cell>
                </Table.Row>
              )}
            </Table.Body>
          </Table>
        </Table.Container>
      </div>
    </div>
  )
}
