import { useMutation, useQuery } from "@tanstack/react-query"
import { ArrowLeftRight, Boxes, Dices, ImageIcon, Loader2, Lock, Sparkles, Wand2, X } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router"
import { toast } from "sonner"
import { ImageViewer } from "@/components/image-viewer"
import { PageHeader } from "@/components/page-header"
import { ParamSlider } from "@/components/param-slider"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, imageUrl, thumbUrl } from "@/lib/api"
import { formatDuration } from "@/lib/format"
import { defaultsFor, useGenStore } from "@/lib/generate-store"
import { useActiveJobs, useLive } from "@/lib/live"
import { useModels } from "@/lib/queries"
import type { ImageRecord, Job, ModelInfo } from "@/lib/types"
import { cn } from "@/lib/utils"

const MAX_SEED = 2 ** 32 - 1

export default function GeneratePage() {
  const { data, isLoading } = useModels()
  const form = useGenStore()
  const installed = useMemo(
    () => (data?.models ?? []).map((m) => ({ ...m, variants: m.variants.filter((v) => v.installed) })).filter((m) => m.variants.length > 0),
    [data],
  )
  const model = installed.find((m) => m.id === form.model_id)
  const variant = model?.variants.find((v) => v.id === form.variant_id)

  // Keep the selection valid (first launch, deleted model, …)
  useEffect(() => {
    if (!data || installed.length === 0) return
    if (!model || !variant) {
      const m = model ?? installed[0]
      const v = m.variants[0]
      form.set({ model_id: m.id, variant_id: v.id, addon_id: null })
      form.applyDefaults(defaultsFor(m, v.id, null))
    } else if (form.addon_id && !model.addons.find((a) => a.id === form.addon_id)?.installed) {
      form.set({ addon_id: null })
    }
  }, [data, installed, model, variant]) // eslint-disable-line react-hooks/exhaustive-deps

  const selectModel = (key: string) => {
    const [mid, vid] = key.split("::")
    const m = installed.find((x) => x.id === mid)!
    const sameModel = mid === form.model_id
    const addon = sameModel ? form.addon_id : null
    form.set({ model_id: mid, variant_id: vid, addon_id: addon })
    form.applyDefaults(defaultsFor(m, vid, addon), { keepSize: sameModel })
  }

  const selectAddon = (value: string) => {
    if (!model) return
    const addon = value === "none" ? null : value
    form.set({ addon_id: addon })
    form.applyDefaults(defaultsFor(model, form.variant_id, addon), { keepSize: true })
  }

  const generate = useMutation({
    mutationFn: () =>
      api.generate({
        model_id: form.model_id,
        variant_id: form.variant_id,
        addon_id: form.addon_id,
        prompt: form.prompt,
        negative_prompt: form.negative_prompt,
        width: form.width,
        height: form.height,
        steps: form.steps,
        cfg: form.cfg,
        sampler: form.sampler,
        scheduler: form.scheduler,
        seed: form.random_seed ? -1 : form.seed,
        batch_count: form.batch_count,
      }),
    onError: (e) => toast.error("Could not queue", { description: e.message }),
  })

  const canGenerate = !!model && !!variant && form.prompt.trim().length > 0
  const submit = () => canGenerate && generate.mutate()

  return (
    <div className="flex h-svh flex-col">
      <PageHeader title="Generate" description={model ? `${model.name} · ${variant?.name}` : "Text to image"} />
      {isLoading ? (
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="animate-spin text-muted-foreground" />
        </div>
      ) : installed.length === 0 ? (
        <NoModels />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <ScrollArea className="border-b lg:w-[400px] lg:shrink-0 lg:border-r lg:border-b-0">
            <form
              className="space-y-5 p-4"
              onSubmit={(e) => {
                e.preventDefault()
                submit()
              }}
            >
              <div className="space-y-2">
                <Label className="text-xs text-muted-foreground">Model</Label>
                <Select value={model && variant ? `${model.id}::${variant.id}` : undefined} onValueChange={selectModel}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder="Choose a model" />
                  </SelectTrigger>
                  <SelectContent position="popper">
                    {installed.map((m) => (
                      <SelectGroup key={m.id}>
                        <SelectLabel>{m.name}</SelectLabel>
                        {m.variants.map((v) => (
                          <SelectItem key={v.id} value={`${m.id}::${v.id}`}>
                            {m.name} · {v.name}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {model && model.addons.length > 0 && <AddonPicker model={model} value={form.addon_id} onChange={selectAddon} />}

              <div className="space-y-2">
                <Label htmlFor="prompt" className="text-xs text-muted-foreground">
                  Prompt
                </Label>
                <Textarea
                  id="prompt"
                  value={form.prompt}
                  onChange={(e) => form.set({ prompt: e.target.value })}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                      e.preventDefault()
                      submit()
                    }
                  }}
                  placeholder="Describe the image you want… (Ctrl+Enter to generate)"
                  className="min-h-32 resize-y text-sm"
                />
              </div>

              {form.cfg > 1 && (
                <div className="space-y-2">
                  <Label htmlFor="neg" className="text-xs text-muted-foreground">
                    Negative prompt
                  </Label>
                  <Textarea
                    id="neg"
                    value={form.negative_prompt}
                    onChange={(e) => form.set({ negative_prompt: e.target.value })}
                    placeholder="What to avoid (only used when CFG > 1)"
                    className="min-h-16 resize-y text-sm"
                  />
                </div>
              )}

              <SizePicker model={model!} />

              <ParamSlider
                label="Steps"
                hint={variant?.fixed_steps ? "This checkpoint uses a fixed 8-step schedule." : "More steps = more detail, slower. Turbo models need very few."}
                value={form.steps}
                min={1}
                max={60}
                inputMax={150}
                disabled={variant?.fixed_steps}
                onChange={(steps) => form.set({ steps })}
              />
              <ParamSlider
                label="CFG"
                hint="Prompt adherence. 1 disables classifier-free guidance (faster, required for turbo/distilled models)."
                value={form.cfg}
                min={1}
                max={10}
                step={0.1}
                inputMax={30}
                onChange={(cfg) => form.set({ cfg })}
              />

              <SeedField />

              <ParamSlider label="Batch count" hint="Images generated one after another." value={form.batch_count} min={1} max={16} inputMax={64} onChange={(batch_count) => form.set({ batch_count })} />

              <Collapsible>
                <CollapsibleTrigger asChild>
                  <Button variant="ghost" size="sm" className="-ml-2 text-muted-foreground">
                    Advanced sampling
                  </Button>
                </CollapsibleTrigger>
                <CollapsibleContent className="grid grid-cols-2 gap-3 pt-2">
                  <div className="space-y-2">
                    <Label className="text-xs text-muted-foreground">Sampler</Label>
                    <Select value={form.sampler} onValueChange={(sampler) => form.set({ sampler })}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent position="popper" className="max-h-72">
                        {(data?.samplers ?? []).map((s) => (
                          <SelectItem key={s} value={s}>
                            {s}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-2">
                    <Label className="text-xs text-muted-foreground">Scheduler</Label>
                    <Select value={form.scheduler} onValueChange={(scheduler) => form.set({ scheduler })} disabled={variant?.fixed_steps}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent position="popper">
                        {(data?.schedulers ?? []).map((s) => (
                          <SelectItem key={s} value={s}>
                            {s}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="col-span-2"
                    onClick={() => model && form.applyDefaults(defaultsFor(model, form.variant_id, form.addon_id), { keepSize: true })}
                  >
                    Reset to model defaults
                  </Button>
                </CollapsibleContent>
              </Collapsible>

              <Button type="submit" size="lg" className="sticky bottom-3 w-full shadow-lg" disabled={!canGenerate || generate.isPending}>
                {generate.isPending ? <Loader2 className="animate-spin" /> : <Wand2 />}
                Generate{form.batch_count > 1 ? ` ${form.batch_count} images` : ""}
              </Button>
            </form>
          </ScrollArea>
          <OutputPanel />
        </div>
      )}
    </div>
  )
}

function NoModels() {
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="max-w-md space-y-4 text-center">
        <div className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-primary/10 text-primary">
          <Boxes className="size-7" />
        </div>
        <h2 className="text-xl font-semibold">Download a model to get started</h2>
        <p className="text-sm text-muted-foreground">
          Models run entirely on your GPU. Z-Image-Turbo is the fastest to start with; the Qwen-Image 2.1 models give the best prompt following.
        </p>
        <Button asChild>
          <Link to="/models">
            <Boxes /> Open model library
          </Link>
        </Button>
      </div>
    </div>
  )
}

function AddonPicker({ model, value, onChange }: { model: ModelInfo; value: string | null; onChange: (v: string) => void }) {
  return (
    <div className="space-y-2">
      <Label className="text-xs text-muted-foreground">Speed LoRA</Label>
      <ToggleGroup type="single" variant="outline" size="sm" value={value ?? "none"} onValueChange={(v) => v && onChange(v)} className="w-full">
        <ToggleGroupItem value="none" className="flex-1">
          Off
        </ToggleGroupItem>
        {model.addons.map((a) => (
          <Tooltip key={a.id}>
            <TooltipTrigger asChild>
              <span className="flex flex-1">
                <ToggleGroupItem value={a.id} disabled={!a.installed} className="w-full">
                  {a.name.replace("Turbo LoRA · ", "Turbo ")}
                </ToggleGroupItem>
              </span>
            </TooltipTrigger>
            <TooltipContent>{a.installed ? a.description : "Download it on the Models page first."}</TooltipContent>
          </Tooltip>
        ))}
      </ToggleGroup>
    </div>
  )
}

function SizePicker({ model }: { model: ModelInfo }) {
  const { width, height, set } = useGenStore()
  const current = model.presets.find((p) => p.width === width && p.height === height)
  const snap = (v: number) => Math.min(4096, Math.max(256, Math.round(v / 16) * 16))
  const [w, setW] = useState(String(width))
  const [h, setH] = useState(String(height))
  useEffect(() => setW(String(width)), [width])
  useEffect(() => setH(String(height)), [height])
  const mp = (width * height) / 1e6

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <Label className="text-xs text-muted-foreground">Size</Label>
        <span className={cn("text-xs tabular-nums", mp > 4.5 ? "text-amber-500" : "text-muted-foreground")}>{mp.toFixed(2)} MP</span>
      </div>
      <Select
        value={current ? `${current.width}x${current.height}` : "custom"}
        onValueChange={(v) => {
          if (v === "custom") return
          const [pw, ph] = v.split("x").map(Number)
          set({ width: pw, height: ph })
        }}
      >
        <SelectTrigger className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent position="popper" className="max-h-80">
          {model.presets.map((p) => (
            <SelectItem key={p.label} value={`${p.width}x${p.height}`}>
              <span className="w-24">{p.label}</span>
              <span className="text-muted-foreground tabular-nums">
                {p.width}×{p.height}
              </span>
            </SelectItem>
          ))}
          <SelectItem value="custom" disabled={!!current}>
            Custom
          </SelectItem>
        </SelectContent>
      </Select>
      <div className="flex items-center gap-2">
        <Input
          aria-label="Width"
          value={w}
          inputMode="numeric"
          onChange={(e) => setW(e.target.value)}
          onBlur={() => set({ width: snap(Number(w) || width) })}
          className="tabular-nums"
        />
        <Button type="button" size="icon" variant="ghost" onClick={() => set({ width: height, height: width })} aria-label="Swap width and height">
          <ArrowLeftRight />
        </Button>
        <Input
          aria-label="Height"
          value={h}
          inputMode="numeric"
          onChange={(e) => setH(e.target.value)}
          onBlur={() => set({ height: snap(Number(h) || height) })}
          className="tabular-nums"
        />
      </div>
    </div>
  )
}

function SeedField() {
  const { seed, random_seed, set } = useGenStore()
  return (
    <div className="space-y-2">
      <Label className="text-xs text-muted-foreground">Seed</Label>
      <div className="flex gap-2">
        <Input
          value={random_seed ? "random" : seed}
          disabled={random_seed}
          inputMode="numeric"
          onChange={(e) => {
            const n = Number(e.target.value.replace(/\D/g, ""))
            if (Number.isFinite(n)) set({ seed: Math.min(n, Number.MAX_SAFE_INTEGER) })
          }}
          className="font-mono"
        />
        <Tooltip>
          <TooltipTrigger asChild>
            <Button type="button" variant={random_seed ? "default" : "outline"} size="icon" onClick={() => set({ random_seed: !random_seed })}>
              {random_seed ? <Dices /> : <Lock />}
            </Button>
          </TooltipTrigger>
          <TooltipContent>{random_seed ? "Random seed each image (click to lock)" : "Seed locked (click for random)"}</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button type="button" variant="outline" size="icon" onClick={() => set({ seed: Math.floor(Math.random() * MAX_SEED), random_seed: false })}>
              <Sparkles />
            </Button>
          </TooltipTrigger>
          <TooltipContent>New fixed seed</TooltipContent>
        </Tooltip>
      </div>
    </div>
  )
}

function OutputPanel() {
  const active = useActiveJobs()
  const running = active.find((j) => j.state === "running")
  const queued = active.filter((j) => j.state === "queued")
  const previews = useLive((s) => s.previews)
  const { data: recent } = useQuery({ queryKey: ["recent"], queryFn: () => api.images({ limit: 24 }) })
  const recentItems = recent?.items ?? []
  const [viewer, setViewer] = useState<number | null>(null)
  const latest = recentItems[0]

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="relative flex min-h-[50vh] flex-1 items-center justify-center overflow-hidden bg-muted/30 p-4">
        {running ? (
          <RunningView job={running} preview={previews[running.id]} />
        ) : latest ? (
          <button className="group flex h-full w-full items-center justify-center" onClick={() => setViewer(0)}>
            <img
              key={latest.id}
              src={imageUrl(latest.id)}
              alt={latest.prompt}
              className="max-h-full max-w-full rounded-lg object-contain shadow-xl transition group-hover:brightness-105"
            />
          </button>
        ) : (
          <div className="flex flex-col items-center gap-3 text-muted-foreground">
            <ImageIcon className="size-12 opacity-40" />
            <p className="text-sm">Your images will appear here</p>
          </div>
        )}
      </div>
      {queued.length > 0 && (
        <div className="flex items-center gap-2 overflow-x-auto border-t px-4 py-2">
          <span className="shrink-0 text-xs text-muted-foreground">Queued</span>
          {queued.map((j) => (
            <QueuedChip key={j.id} job={j} />
          ))}
        </div>
      )}
      {recentItems.length > 0 && (
        <div className="border-t">
          <div className="flex gap-2 overflow-x-auto p-3">
            {recentItems.map((img: ImageRecord, i: number) => (
              <button
                key={img.id}
                onClick={() => setViewer(i)}
                className="size-20 shrink-0 overflow-hidden rounded-md ring-primary transition hover:ring-2 focus-visible:ring-2 focus-visible:outline-none"
              >
                <img src={thumbUrl(img.id)} alt="" loading="lazy" className="size-full object-cover" />
              </button>
            ))}
            <Button variant="ghost" className="h-20 shrink-0" asChild>
              <Link to="/gallery">View all</Link>
            </Button>
          </div>
        </div>
      )}
      <ImageViewer images={recentItems} index={viewer} onIndexChange={setViewer} />
    </div>
  )
}

function RunningView({ job, preview }: { job: Job; preview?: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(t)
  }, [])
  const total = job.request.batch_count
  const stepPct = job.total_steps ? (job.step / job.total_steps) * 100 : 0
  const overall = ((job.index + stepPct / 100) / total) * 100
  const elapsed = job.started_at ? now / 1000 - job.started_at : 0
  const cancel = useMutation({ mutationFn: () => api.cancelJob(job.id) })
  const aspect = job.request.width / job.request.height

  return (
    <div className="flex h-full w-full flex-col items-center justify-center gap-4">
      <div className="relative flex max-h-[calc(100%-5rem)] w-full flex-1 items-center justify-center">
        <div
          className="checkerboard relative max-h-full max-w-full overflow-hidden rounded-lg shadow-xl"
          style={{ aspectRatio: aspect, height: aspect < 1.4 ? "100%" : undefined, width: aspect >= 1.4 ? "100%" : undefined }}
        >
          {preview ? (
            <img src={preview} alt="" className="size-full object-contain" />
          ) : (
            <div className="flex size-full items-center justify-center bg-muted/60">
              <Loader2 className="size-8 animate-spin text-muted-foreground" />
            </div>
          )}
        </div>
      </div>
      <div className="w-full max-w-xl space-y-2">
        <div className="flex items-center justify-between gap-3 text-sm">
          <div className="flex items-center gap-2">
            <Loader2 className="size-4 animate-spin text-primary" />
            <span className="font-medium">{job.stage || "Starting"}</span>
            {job.stage === "Sampling" && (
              <span className="text-muted-foreground tabular-nums">
                step {job.step}/{job.total_steps}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {total > 1 && (
              <Badge variant="secondary" className="tabular-nums">
                image {job.index + 1}/{total}
              </Badge>
            )}
            <span className="text-xs text-muted-foreground tabular-nums">{formatDuration(elapsed)}</span>
            <Button size="sm" variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
              <X /> Cancel
            </Button>
          </div>
        </div>
        <Progress value={total > 1 ? overall : stepPct} />
      </div>
    </div>
  )
}

function QueuedChip({ job }: { job: Job }) {
  const cancel = useMutation({ mutationFn: () => api.cancelJob(job.id) })
  return (
    <Badge variant="outline" className="max-w-56 shrink-0 gap-1 py-1">
      <span className="truncate">{job.request.prompt}</span>
      {job.request.batch_count > 1 && <span className="text-muted-foreground">×{job.request.batch_count}</span>}
      <button className="ml-1 rounded-sm opacity-60 hover:opacity-100" onClick={() => cancel.mutate()} aria-label="Cancel">
        <X className="size-3" />
      </button>
    </Badge>
  )
}

