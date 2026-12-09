import { useMutation, useQuery } from "@tanstack/react-query"
import { Cpu, Gauge, HardDrive, MemoryStick, RefreshCw, Thermometer, Zap } from "lucide-react"
import { useEffect, useMemo, useRef } from "react"
import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts"
import { toast } from "sonner"
import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart"
import { Progress } from "@/components/ui/progress"
import { api } from "@/lib/api"
import { formatBytes, pct } from "@/lib/format"
import { useLive } from "@/lib/live"
import type { SystemSample } from "@/lib/types"
import { cn } from "@/lib/utils"

const GB = 1024 ** 3

export default function SystemPage() {
  const { data: info, refetch } = useQuery({ queryKey: ["system"], queryFn: api.system })
  const live = useLive((s) => s.samples)
  const engine = useLive((s) => s.engine) ?? info?.engine
  const liveLog = useLive((s) => s.engineLog)

  const samples = useMemo(() => {
    const base = info?.history ?? []
    const lastT = base.length ? base[base.length - 1].t : 0
    return [...base, ...live.filter((s) => s.t > lastT)].slice(-300)
  }, [info, live])
  const cur: SystemSample | undefined = samples[samples.length - 1]
  const gpu = cur?.gpus[0]
  const gpuName = info?.static.gpus[0]?.name

  const free = useMutation({
    mutationFn: api.freeVram,
    onSuccess: () => toast.success("Models unloaded from VRAM"),
    onError: (e) => toast.error(e.message),
  })
  const restart = useMutation({
    mutationFn: api.restartEngine,
    onSuccess: () => toast.info("Engine restarting…"),
    onError: (e) => toast.error(e.message),
  })

  const chartData = samples.map((s) => ({
    t: s.t,
    gpu: s.gpus[0]?.util ?? 0,
    vram: s.gpus[0] ? +(s.gpus[0].vram_used / GB).toFixed(2) : 0,
    cpu: +s.cpu.toFixed(1),
    ram: +(s.ram_used / GB).toFixed(2),
  }))

  const log = useMemo(() => {
    const initial = info?.engine_log ?? []
    return [...initial, ...liveLog].slice(-400)
  }, [info, liveLog])

  const engineInfo = info?.engine_info as Record<string, string> | null | undefined

  return (
    <div className="flex min-h-svh flex-col">
      <PageHeader title="System" description={gpuName ? `${gpuName} · ${info?.static.os}` : info?.static.os}>
        <Button variant="outline" size="sm" onClick={() => free.mutate()} disabled={free.isPending || engine?.state !== "ready"}>
          <Zap /> Free VRAM
        </Button>
        <Button variant="outline" size="sm" onClick={() => restart.mutate()} disabled={restart.isPending}>
          <RefreshCw /> Restart engine
        </Button>
      </PageHeader>
      <div className="space-y-4 p-4">
        {info && !info.static.nvml && (
          <Card className="border-amber-500/50">
            <CardContent className="text-sm">No NVIDIA GPU detected (NVML unavailable). Generation needs an NVIDIA GPU with a recent driver.</CardContent>
          </Card>
        )}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            icon={Gauge}
            title="GPU"
            value={gpu ? `${gpu.util}%` : "–"}
            sub={gpu ? [gpu.temp != null && `${gpu.temp}°C`, gpu.power != null && `${gpu.power.toFixed(0)} W${gpu.power_limit ? ` / ${gpu.power_limit.toFixed(0)} W` : ""}`, gpu.clock_sm != null && `${gpu.clock_sm} MHz`].filter(Boolean).join(" · ") : ""}
            percent={gpu?.util}
          />
          <StatCard
            icon={MemoryStick}
            title="VRAM"
            value={gpu ? formatBytes(gpu.vram_used) : "–"}
            sub={gpu ? `of ${formatBytes(gpu.vram_total)}` : ""}
            percent={gpu ? pct(gpu.vram_used, gpu.vram_total) : undefined}
          />
          <StatCard icon={Cpu} title="CPU" value={cur ? `${cur.cpu.toFixed(0)}%` : "–"} sub={info ? `${info.static.cpu_cores} cores / ${info.static.cpu_threads} threads` : ""} percent={cur?.cpu} />
          <StatCard
            icon={HardDrive}
            title="RAM"
            value={cur ? formatBytes(cur.ram_used) : "–"}
            sub={cur ? `of ${formatBytes(cur.ram_total)}` : ""}
            percent={cur ? pct(cur.ram_used, cur.ram_total) : undefined}
          />
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <MetricChart
            title="GPU utilisation & CPU"
            data={chartData}
            unit="%"
            max={100}
            config={{ gpu: { label: "GPU", color: "var(--chart-1)" }, cpu: { label: "CPU", color: "var(--chart-2)" } }}
          />
          <MetricChart
            title="Memory"
            data={chartData}
            unit=" GB"
            max={Math.ceil(Math.max((gpu?.vram_total ?? 0) / GB, (cur?.ram_total ?? 0) / GB))}
            config={{ vram: { label: "VRAM", color: "var(--chart-1)" }, ram: { label: "RAM", color: "var(--chart-3)" } }}
          />
        </div>

        <div className="grid gap-4 xl:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                Engine
                <Badge
                  variant="outline"
                  className={cn(
                    engine?.state === "ready" && "border-emerald-500/50 text-emerald-500",
                    engine?.state === "starting" && "border-amber-500/50 text-amber-500",
                    engine?.state === "crashed" && "border-red-500/50 text-red-500",
                  )}
                >
                  {engine?.state ?? "unknown"}
                </Badge>
              </CardTitle>
              <CardDescription>Headless ComfyUI running the models</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <Row label="ComfyUI" value={engineInfo?.comfyui_version} />
              <Row label="PyTorch" value={engineInfo?.pytorch_version} />
              <Row label="Python" value={engineInfo?.python_version?.split(" ")[0]} />
              <Row label="Images" value={info ? `${info.gallery.count} (${formatBytes(info.gallery.bytes)})` : undefined} />
              <Row label="Disk free" value={cur ? `${formatBytes(cur.disk_free)} of ${formatBytes(cur.disk_total)}` : undefined} />
              <Row label="Data folder" value={info?.paths.data} mono />
              {engine?.state === "crashed" && <pre className="max-h-40 overflow-auto rounded bg-red-500/10 p-2 text-xs whitespace-pre-wrap text-red-400">{engine.error}</pre>}
              <div className="flex gap-2 pt-2">
                <Button variant="outline" size="sm" onClick={() => api.openFolder("logs")}>
                  Open logs
                </Button>
                <Button variant="ghost" size="sm" onClick={() => refetch()}>
                  Refresh
                </Button>
              </div>
            </CardContent>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Thermometer className="size-4" /> Engine log
              </CardTitle>
            </CardHeader>
            <CardContent>
              <LogView lines={log} />
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}

function StatCard({ icon: Icon, title, value, sub, percent }: { icon: typeof Cpu; title: string; value: string; sub: string; percent?: number }) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardDescription className="flex items-center gap-2">
          <Icon className="size-4" /> {title}
        </CardDescription>
        <CardTitle className="text-2xl tabular-nums">{value}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        <Progress value={percent ?? 0} className="h-1.5" />
        <p className="truncate text-xs text-muted-foreground tabular-nums">{sub || " "}</p>
      </CardContent>
    </Card>
  )
}

function MetricChart({ title, data, unit, max, config }: { title: string; data: Record<string, number>[]; unit: string; max: number; config: ChartConfig }) {
  const keys = Object.keys(config)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">{title}</CardTitle>
        <CardDescription>Last 5 minutes</CardDescription>
      </CardHeader>
      <CardContent>
        <ChartContainer config={config} className="aspect-auto h-56 w-full">
          <AreaChart data={data} margin={{ left: 0, right: 8, top: 4 }}>
            <defs>
              {keys.map((k) => (
                <linearGradient key={k} id={`fill-${k}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={`var(--color-${k})`} stopOpacity={0.5} />
                  <stop offset="95%" stopColor={`var(--color-${k})`} stopOpacity={0.05} />
                </linearGradient>
              ))}
            </defs>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="t" tickLine={false} axisLine={false} minTickGap={48} tickFormatter={(t) => new Date(t * 1000).toLocaleTimeString([], { minute: "2-digit", second: "2-digit" })} />
            <YAxis domain={[0, max || "auto"]} tickLine={false} axisLine={false} width={40} tickFormatter={(v) => `${v}${unit.trim()}`} />
            <ChartTooltip
              cursor={false}
              content={
                <ChartTooltipContent
                  labelFormatter={(_, p) => (p?.[0]?.payload?.t ? new Date(p[0].payload.t * 1000).toLocaleTimeString() : "")}
                  formatter={(v, name) => (
                    <div className="flex w-full justify-between gap-4">
                      <span className="text-muted-foreground">{config[name as string]?.label}</span>
                      <span className="font-mono tabular-nums">
                        {v}
                        {unit}
                      </span>
                    </div>
                  )}
                />
              }
            />
            {keys.map((k) => (
              <Area key={k} dataKey={k} type="monotone" stroke={`var(--color-${k})`} fill={`url(#fill-${k})`} strokeWidth={2} isAnimationActive={false} dot={false} />
            ))}
          </AreaChart>
        </ChartContainer>
      </CardContent>
    </Card>
  )
}

function Row({ label, value, mono }: { label: string; value?: string | null; mono?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <span className="text-muted-foreground">{label}</span>
      <span className={cn("truncate text-right", mono && "font-mono text-xs")} title={value ?? undefined}>
        {value ?? "–"}
      </span>
    </div>
  )
}

function LogView({ lines }: { lines: string[] }) {
  const ref = useRef<HTMLPreElement>(null)
  const stick = useRef(true)
  useEffect(() => {
    const el = ref.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [lines])
  return (
    <pre
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
      }}
      className="h-72 overflow-auto rounded-md bg-muted/50 p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap"
    >
      {lines.length ? lines.join("\n") : "No output yet."}
    </pre>
  )
}
