import * as React from "react"
import {
  RiArrowRightSLine,
  RiBarChart2Line,
  RiFileList3Line,
  RiFlashlightLine,
  RiGitBranchLine,
  RiLock2Line,
  RiMoonLine,
  RiRefreshLine,
  RiSidebarFoldLine,
  RiSidebarUnfoldLine,
  RiSparkling2Line,
  RiSunLine,
} from "@create-ui/assets/icons"

import {
  BENCHMARK_SNAPSHOT,
  PRISM_THEME,
  SEED_PACKETS,
  type BenchmarkReport,
  type DocumentPacket,
  type PersistedRunSummary,
  type ProviderName,
  type WorkflowRunResult,
} from "@/data/studioData"
import { ArchitectureMcpView } from "@/views/ArchitectureMcpView"
import { BenchmarksView } from "@/views/BenchmarksView"
import { PacketRegistryView } from "@/views/PacketRegistryView"
import { WorkflowStudioView } from "@/views/WorkflowStudioView"
import {
  Avatar,
  AvatarBadge,
  AvatarBadgeStatus,
  AvatarText,
} from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb"
import { Button, ButtonLabel } from "@/components/ui/button"
import {
  SegmentedControl,
  SegmentedControlItem,
} from "@/components/ui/segmented-control"
import {
  Sidebar,
  SidebarBrand,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import { Switch } from "@/components/ui/switch"
import { Toaster, toast } from "@/components/ui/toast"

type NavView = "studio" | "registry" | "benchmarks" | "architecture"

const VIEW_META: Record<NavView, { title: string; subtitle: string }> = {
  studio: {
    title: "Workflow Studio",
    subtitle:
      "Multi-document SSE pipeline with MCP span retrieval & strict verification",
  },
  registry: {
    title: "Packet & Audit Registry",
    subtitle: "Searchable enterprise packets and persisted workflow run audits",
  },
  benchmarks: {
    title: "Benchmarks & Caching",
    subtitle:
      "Real 25-packet regression metrics: p95 latency, 250 MCP schemas & caching ROI",
  },
  architecture: {
    title: "Architecture & MCP",
    subtitle:
      "Anthropic Direct vs. AWS Bedrock provider abstraction and JSON-RPC 2.0 tools",
  },
}

export default function App() {
  const [view, setView] = React.useState<NavView>("studio")
  const [dark, setDark] = React.useState(false)
  const [provider, setProvider] = React.useState<ProviderName>("anthropic")
  const [promptCaching, setPromptCaching] = React.useState(true)

  const [packets, setPackets] = React.useState<DocumentPacket[]>(SEED_PACKETS)
  const [selectedPacketId, setSelectedPacketId] = React.useState<string>(
    SEED_PACKETS[0].packet_id,
  )
  const [runs, setRuns] = React.useState<PersistedRunSummary[]>([])
  const [benchmark, setBenchmark] =
    React.useState<BenchmarkReport>(BENCHMARK_SNAPSHOT)
  const [jwtToken, setJwtToken] = React.useState<string | null>(null)
  const [sessionUser, setSessionUser] = React.useState({
    email: "analyst@deloitte-studio.ai",
    name: "Elena Vance",
    role: "Principal AI Architect",
  })

  // Enforce Prism theme on <html> and toggle dark mode cleanly
  React.useEffect(() => {
    document.documentElement.dataset.theme = "prism"
    document.documentElement.classList.toggle("dark", dark)
  }, [dark])

  // Acquire HS256 JWT + hydrate live packets, runs, and benchmark data when backend is reachable
  const refreshJwtSession = React.useCallback(async (notify = false) => {
    try {
      const resp = await fetch("/api/auth/demo-token", { method: "POST" })
      if (resp.ok) {
        const data = await resp.json()
        setJwtToken(data.access_token)
        if (data.user) {
          setSessionUser({
            email: data.user.email,
            name: data.user.name,
            role: data.user.role,
          })
        }
        if (notify) {
          toast({
            variant: "success",
            appearance: "soft",
            title: "JWT session rotated (HS256)",
            description: `Issued 24h bearer token for ${data.user?.email ?? "analyst@deloitte-studio.ai"}`,
            progress: true,
          })
        }
        return
      }
    } catch {
      // Offline preview token
    }
    const localToken = `eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.studio_${Date.now().toString(36)}.verified`
    setJwtToken(localToken)
    if (notify) {
      toast({
        variant: "info",
        appearance: "soft",
        title: "Demo JWT session active",
        description: "Local studio token refreshed for preview mode",
        progress: true,
      })
    }
  }, [])

  React.useEffect(() => {
    void refreshJwtSession(false)
    ;(async () => {
      try {
        const [pktsResp, runsResp, benchResp] = await Promise.all([
          fetch("/api/packets"),
          fetch("/api/workflows/runs"),
          fetch("/api/benchmark"),
        ])
        if (pktsResp.ok) {
          const data = (await pktsResp.json()) as DocumentPacket[]
          if (Array.isArray(data) && data.length > 0) {
            setPackets(data)
            setSelectedPacketId(data[0].packet_id)
          }
        }
        if (runsResp.ok) {
          const rdata = await runsResp.json()
          if (Array.isArray(rdata.runs)) setRuns(rdata.runs)
        }
        if (benchResp.ok) {
          const bdata = (await benchResp.json()) as BenchmarkReport
          if (bdata && bdata.summary) setBenchmark(bdata)
        }
      } catch {
        // Use exact embedded snapshots
      }
    })()
  }, [refreshJwtSession])

  const handleRunCompleted = (res: WorkflowRunResult) => {
    const summary: PersistedRunSummary = {
      run_id: res.run_id,
      packet_id: res.packet_id,
      packet_title: res.packet_title,
      provider: res.provider,
      model: res.model,
      prompt_caching_enabled: res.prompt_caching_enabled,
      cache_hit: res.cache_hit,
      obligations_count: res.obligations.length,
      contradictions_count: res.contradictions.length,
      citation_accuracy_pct: res.verification.citation_accuracy_pct,
      rejected_claims: res.verification.rejected_ungrounded_claims,
      cost_usd: res.token_usage.estimated_cost_usd,
      latency_ms: res.latency_ms,
      created_by: res.created_by,
      created_at: res.created_at,
    }
    setRuns((prev) => [
      summary,
      ...prev.filter((r) => r.run_id !== summary.run_id),
    ])
  }

  const handleOpenPacketInStudio = (packetId: string) => {
    setSelectedPacketId(packetId)
    setView("studio")
  }

  const navItems: {
    id: NavView
    label: string
    icon: React.ReactNode
    badge?: string
  }[] = [
    {
      id: "studio",
      label: "Workflow Studio",
      icon: <RiSparkling2Line />,
      badge: "SSE",
    },
    {
      id: "registry",
      label: "Packet & Audit Registry",
      icon: <RiFileList3Line />,
      badge: String(packets.length),
    },
    {
      id: "benchmarks",
      label: "Benchmarks & Caching",
      icon: <RiBarChart2Line />,
      badge: "25",
    },
    {
      id: "architecture",
      label: "Architecture & MCP",
      icon: <RiGitBranchLine />,
    },
  ]

  const activePacket =
    packets.find((p) => p.packet_id === selectedPacketId) ?? packets[0]

  return (
    <div className="bg-canvas text-body flex min-h-screen w-full">
      <Toaster position="bottom-right" />

      {/* Collapsible Create UI Pro Sidebar */}
      <aside className="sticky top-0 h-screen shrink-0">
        <Sidebar className="h-full">
          <SidebarHeader>
            <SidebarBrand
              logo={
                <span
                  className="flex size-8 shrink-0 items-center justify-center rounded-xl text-white shadow-sm"
                  style={{ background: PRISM_THEME.promoGradient }}
                >
                  <RiSparkling2Line className="size-4" />
                </span>
              }
              logoClassName="bg-transparent p-component-none [&_svg]:size-auto"
              title="Claude Studio"
              subtitle="Enterprise MCP · Prism"
            />
            <SidebarTrigger aria-label="Toggle sidebar">
              <RiSidebarFoldLine className="group-data-[state=collapsed]/sidebar:hidden" />
              <RiSidebarUnfoldLine className="hidden group-data-[state=collapsed]/sidebar:block" />
            </SidebarTrigger>
          </SidebarHeader>

          <SidebarContent>
            <SidebarGroup>
              <SidebarGroupLabel>Workspace</SidebarGroupLabel>
              <SidebarMenu
                value={view}
                onValueChange={(v) => setView(v as NavView)}
              >
                {navItems.map((item) => (
                  <SidebarMenuItem key={item.id}>
                    <SidebarMenuButton
                      value={item.id}
                      tooltip={item.label}
                      leading={item.icon}
                      trailing={
                        item.badge ? (
                          <Badge
                            variant={view === item.id ? "primary" : "neutral"}
                            appearance="soft"
                            size="xs"
                          >
                            {item.badge}
                          </Badge>
                        ) : (
                          <RiArrowRightSLine />
                        )
                      }
                      label={item.label}
                    />
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroup>

            <div className="border-light bg-subtle/50 mx-2 mt-4 flex flex-col gap-2 rounded-xl border p-3.5 group-data-[state=collapsed]/sidebar:hidden">
              <div className="flex items-center justify-between">
                <span className="text-ui-caption-xs text-strongest font-semibold">
                  Regression Gate
                </span>
                <Badge variant="success" appearance="soft" size="xs">
                  Passing
                </Badge>
              </div>
              <div className="flex flex-col gap-1 text-[11px] text-placeholder">
                <div className="flex justify-between">
                  <span>p95 (Cached)</span>
                  <span className="font-mono text-strongest">
                    {benchmark.summary.p95_latency_cached_ms} ms
                  </span>
                </div>
                <div className="flex justify-between">
                  <span>MCP Schemas</span>
                  <span className="font-mono text-strongest">
                    {benchmark.summary.structured_tool_calls_passed}/
                    {benchmark.summary.structured_tool_calls_total}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span>Citation Acc.</span>
                  <span className="font-mono text-strongest">
                    {benchmark.summary.citation_accuracy_pct}%
                  </span>
                </div>
              </div>
            </div>
          </SidebarContent>

          <SidebarFooter>
            <div className="flex items-center gap-2.5 px-1 py-1">
              <Avatar size="sm">
                <AvatarText>EV</AvatarText>
                <AvatarBadge>
                  <AvatarBadgeStatus variant="online" />
                </AvatarBadge>
              </Avatar>
              <div className="flex min-w-0 flex-1 flex-col group-data-[state=collapsed]/sidebar:hidden">
                <span className="text-body-xs text-strongest truncate font-medium">
                  {sessionUser.name}
                </span>
                <span className="text-[11px] text-placeholder truncate">
                  {sessionUser.email}
                </span>
              </div>
            </div>
          </SidebarFooter>
        </Sidebar>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Topbar: Breadcrumb + Provider SegmentedControl + Prompt Caching + JWT Badge + Dark Mode */}
        <header className="border-light bg-static/90 sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b px-6 py-3 backdrop-blur-md">
          <div className="flex items-center gap-3">
            <Breadcrumb>
              <BreadcrumbItem>
                <button
                  type="button"
                  onClick={() => setView("studio")}
                  className="text-placeholder hover:text-strongest cursor-pointer text-xs font-medium"
                >
                  Claude Enterprise Studio
                </button>
              </BreadcrumbItem>
              <BreadcrumbSeparator>
                <RiArrowRightSLine className="size-3.5" />
              </BreadcrumbSeparator>
              <BreadcrumbItem current>
                <span className="text-strongest text-xs font-semibold">
                  {VIEW_META[view].title}
                </span>
              </BreadcrumbItem>
            </Breadcrumb>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {/* Provider Abstraction Switcher */}
            <SegmentedControl
              variant="primary"
              appearance="grouped"
              size="xs"
              value={provider}
              onValueChange={(val) => {
                const next = val as ProviderName
                setProvider(next)
                toast({
                  variant: "info",
                  appearance: "soft",
                  title:
                    next === "anthropic"
                      ? "Switched to Anthropic Direct API"
                      : "Switched to AWS Bedrock Converse",
                  description:
                    next === "anthropic"
                      ? "Model: claude-sonnet-4-5 · cache_control: ephemeral"
                      : "Model: anthropic.claude-3-5-sonnet-20241022-v2:0 · cachePoint: default",
                  progress: true,
                })
              }}
            >
              <SegmentedControlItem value="anthropic">
                Anthropic Direct API
              </SegmentedControlItem>
              <SegmentedControlItem value="bedrock">
                AWS Bedrock
              </SegmentedControlItem>
            </SegmentedControl>

            {/* Prompt Caching Toggle */}
            <div className="border-light bg-subtle/50 flex items-center gap-2 rounded-lg border px-2.5 py-1">
              <RiFlashlightLine className="text-primary-500 size-3.5" />
              <span className="text-ui-caption-xs text-strongest font-medium">
                Prompt Cache
              </span>
              <Switch
                variant="primary"
                size="sm"
                checked={promptCaching}
                onCheckedChange={setPromptCaching}
                aria-label="Toggle prompt caching"
              />
            </div>

            {/* JWT Session Badge */}
            <Button
              variant="neutral-light"
              appearance="outline"
              size="xs"
              onClick={() => void refreshJwtSession(true)}
              title="Click to rotate HS256 JWT bearer session"
            >
              <RiLock2Line className="text-green-600 dark:text-green-400" />
              <ButtonLabel>
                {jwtToken ? "JWT Active" : "Auth Pending"}
              </ButtonLabel>
              <RiRefreshLine className="size-3 opacity-60" />
            </Button>

            {/* Light / Dark Toggle */}
            <Button
              variant="neutral-light"
              appearance="ghost"
              size="xs"
              aria-label="Toggle dark mode"
              onClick={() => setDark((d) => !d)}
            >
              {dark ? <RiSunLine /> : <RiMoonLine />}
            </Button>
          </div>
        </header>

        {/* View Subtitle Header + Body */}
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col gap-6 px-6 py-6">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <h1
                className="text-heading-h4 font-bold tracking-tight"
                style={{
                  background: PRISM_THEME.headlineGradient,
                  WebkitBackgroundClip: "text",
                  WebkitTextFillColor: "transparent",
                }}
              >
                {VIEW_META[view].title}
              </h1>
              <p className="text-body-sm text-placeholder mt-0.5">
                {VIEW_META[view].subtitle}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="primary" appearance="soft" size="sm">
                Theme: Prism (Violet · Pink · Cyan)
              </Badge>
              <Badge variant="neutral" appearance="outline" size="sm">
                v1.0.0
              </Badge>
            </div>
          </div>

          {view === "studio" && (
            <WorkflowStudioView
              packets={packets}
              selectedPacketId={selectedPacketId}
              onSelectPacket={setSelectedPacketId}
              onPacketCreated={(pkt) => setPackets((prev) => [pkt, ...prev])}
              onRunCompleted={handleRunCompleted}
              provider={provider}
              promptCaching={promptCaching}
              jwtToken={jwtToken}
            />
          )}

          {view === "registry" && (
            <PacketRegistryView
              packets={packets}
              runs={runs}
              onOpenPacketInStudio={handleOpenPacketInStudio}
            />
          )}

          {view === "benchmarks" && <BenchmarksView report={benchmark} />}

          {view === "architecture" && (
            <ArchitectureMcpView activePacket={activePacket} />
          )}
        </main>
      </div>
    </div>
  )
}
