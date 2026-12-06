import * as React from "react"
import {
  RiArrowRightLine,
  RiDatabase2Line,
  RiFileList3Line,
  RiSearch2Line,
} from "@create-ui/assets/icons"

import {
  type DocumentPacket,
  type PersistedRunSummary,
} from "@/data/studioData"
import { Badge } from "@/components/ui/badge"
import { Button, ButtonLabel } from "@/components/ui/button"
import { FeaturedIcon } from "@/components/ui/featured-icon"
import {
  InputGroup,
  InputGroupControl,
  InputGroupSlot,
} from "@/components/ui/input-group"
import { Table } from "@/components/ui/table"

export function PacketRegistryView({
  packets,
  runs,
  onOpenPacketInStudio,
}: {
  packets: DocumentPacket[]
  runs: PersistedRunSummary[]
  onOpenPacketInStudio: (packetId: string) => void
}) {
  const [query, setQuery] = React.useState("")

  const q = query.trim().toLowerCase()
  const filteredPackets = packets.filter(
    (p) =>
      !q ||
      p.title.toLowerCase().includes(q) ||
      p.domain.toLowerCase().includes(q) ||
      p.packet_id.toLowerCase().includes(q),
  )

  const filteredRuns = runs.filter(
    (r) =>
      !q ||
      r.packet_title.toLowerCase().includes(q) ||
      r.provider.toLowerCase().includes(q) ||
      r.run_id.toLowerCase().includes(q),
  )

  return (
    <div className="flex flex-col gap-6">
      {/* Search Header */}
      <div className="border-light bg-static shadow-neutral-xs flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-5">
        <div className="flex items-center gap-3">
          <FeaturedIcon
            variant="primary"
            appearance="soft"
            size="md"
            shape="rounded"
          >
            <RiFileList3Line />
          </FeaturedIcon>
          <div>
            <h2 className="text-heading-h6 text-strongest">
              Enterprise Packet &amp; Audit Registry
            </h2>
            <p className="text-ui-caption-md text-placeholder">
              SQLite / PostgreSQL persisted multi-document packets and verified
              workflow execution audit trails
            </p>
          </div>
        </div>
        <div className="w-full sm:w-80">
          <InputGroup>
            <InputGroupSlot>
              <RiSearch2Line />
            </InputGroupSlot>
            <InputGroupControl
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter packets, domains, or run IDs..."
            />
          </InputGroup>
        </div>
      </div>

      {/* Packets Table */}
      <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-heading-h6 text-strongest">
            Registered Multi-Document Packets
          </h3>
          <Badge variant="primary" appearance="soft" size="sm">
            {filteredPackets.length} Packets
          </Badge>
        </div>
        <Table.Container resizable={false}>
          <Table aria-label="Enterprise document packets">
            <Table.Header>
              <Table.Column id="packet" isRowHeader>
                Packet &amp; ID
              </Table.Column>
              <Table.Column id="domain">Domain</Table.Column>
              <Table.Column id="docs">Documents</Table.Column>
              <Table.Column id="pages" numeric>
                Pages
              </Table.Column>
              <Table.Column id="action">Studio</Table.Column>
            </Table.Header>
            <Table.Body items={filteredPackets}>
              {(pkt) => (
                <Table.Row id={pkt.packet_id}>
                  <Table.Cell>
                    <div className="flex flex-col">
                      <span className="text-body-sm text-strongest font-medium">
                        {pkt.title}
                      </span>
                      <span className="font-mono text-[11px] text-placeholder">
                        {pkt.packet_id}
                      </span>
                    </div>
                  </Table.Cell>
                  <Table.Cell>
                    <Badge variant="neutral" appearance="soft" size="xs">
                      {pkt.domain}
                    </Badge>
                  </Table.Cell>
                  <Table.Cell>
                    <div className="flex flex-wrap gap-1">
                      {pkt.documents.map((d) => (
                        <Badge
                          key={d.doc_id}
                          variant="info"
                          appearance="outline"
                          size="xs"
                        >
                          {d.doc_type}
                        </Badge>
                      ))}
                    </div>
                  </Table.Cell>
                  <Table.Cell numeric>
                    <span className="font-mono text-body-sm text-strongest tabular-nums">
                      {pkt.total_pages}p
                    </span>
                  </Table.Cell>
                  <Table.Cell>
                    <Button
                      variant="primary"
                      appearance="soft"
                      size="xs"
                      onClick={() => onOpenPacketInStudio(pkt.packet_id)}
                    >
                      <ButtonLabel>Analyze</ButtonLabel>
                      <RiArrowRightLine />
                    </Button>
                  </Table.Cell>
                </Table.Row>
              )}
            </Table.Body>
          </Table>
        </Table.Container>
      </div>

      {/* Persisted Workflow Runs Table */}
      <div className="border-light bg-static shadow-neutral-xs flex flex-col gap-4 rounded-2xl border p-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <RiDatabase2Line className="text-primary-500 size-5" />
            <h3 className="text-heading-h6 text-strongest">
              Persisted Workflow Audit Runs
            </h3>
          </div>
          <Badge variant="success" appearance="soft" size="sm">
            {filteredRuns.length} Runs Recorded
          </Badge>
        </div>

        {filteredRuns.length === 0 ? (
          <p className="text-body-sm text-placeholder rounded-xl border border-dashed border-light p-6 text-center">
            No workflow runs recorded yet in this session. Execute an analysis
            in Workflow Studio to persist an audit record.
          </p>
        ) : (
          <Table.Container resizable={false}>
            <Table aria-label="Persisted workflow runs">
              <Table.Header>
                <Table.Column id="run" isRowHeader>
                  Run ID &amp; Packet
                </Table.Column>
                <Table.Column id="provider">Provider &amp; Cache</Table.Column>
                <Table.Column id="findings">Findings</Table.Column>
                <Table.Column id="accuracy" numeric>
                  Citation Acc.
                </Table.Column>
                <Table.Column id="cost" numeric>
                  Cost (USD)
                </Table.Column>
                <Table.Column id="latency" numeric>
                  Latency
                </Table.Column>
              </Table.Header>
              <Table.Body items={filteredRuns}>
                {(run) => (
                  <Table.Row id={run.run_id}>
                    <Table.Cell>
                      <div className="flex flex-col">
                        <span className="font-mono text-xs text-strongest font-semibold">
                          {run.run_id}
                        </span>
                        <span className="text-ui-caption-xs text-placeholder truncate max-w-xs">
                          {run.packet_title}
                        </span>
                      </div>
                    </Table.Cell>
                    <Table.Cell>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge
                          variant={
                            run.provider === "anthropic" ? "primary" : "info"
                          }
                          appearance="soft"
                          size="xs"
                        >
                          {run.provider}
                        </Badge>
                        <Badge
                          variant={run.cache_hit ? "success" : "neutral"}
                          appearance="outline"
                          size="xs"
                        >
                          {run.cache_hit
                            ? "cache hit"
                            : run.prompt_caching_enabled
                              ? "cache write"
                              : "uncached"}
                        </Badge>
                      </div>
                    </Table.Cell>
                    <Table.Cell>
                      <span className="text-body-xs text-body">
                        {run.obligations_count} obl ·{" "}
                        <strong className="text-red-500">
                          {run.contradictions_count} conflicts
                        </strong>
                        {run.rejected_claims > 0
                          ? ` · ${run.rejected_claims} rejected`
                          : ""}
                      </span>
                    </Table.Cell>
                    <Table.Cell numeric>
                      <Badge variant="success" appearance="soft" size="xs">
                        {run.citation_accuracy_pct.toFixed(1)}%
                      </Badge>
                    </Table.Cell>
                    <Table.Cell numeric>
                      <span className="font-mono text-xs text-strongest tabular-nums">
                        ${run.cost_usd.toFixed(4)}
                      </span>
                    </Table.Cell>
                    <Table.Cell numeric>
                      <span className="font-mono text-xs text-strongest tabular-nums">
                        {run.latency_ms.toFixed(2)} ms
                      </span>
                    </Table.Cell>
                  </Table.Row>
                )}
              </Table.Body>
            </Table>
          </Table.Container>
        )}
      </div>
    </div>
  )
}
