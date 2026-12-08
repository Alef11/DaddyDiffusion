import { useMutation, useQueryClient } from "@tanstack/react-query"
import { CheckCircle2, Download, ExternalLink, FolderOpen, HardDrive, Loader2, Scale, Trash2, X } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { PageHeader } from "@/components/page-header"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api } from "@/lib/api"
import { formatBytes, formatDuration, pct } from "@/lib/format"
import { useLive } from "@/lib/live"
import { useModels } from "@/lib/queries"
import type { DownloadTask, ModelInfo } from "@/lib/types"

export default function ModelsPage() {
  const { data, isLoading } = useModels()
  const disk = useLive((s) => s.samples[s.samples.length - 1])

  return (
    <div className="flex min-h-svh flex-col">
      <PageHeader title="Models" description="Download models to run locally on your GPU">
        {disk && (
          <Badge variant="outline" className="gap-1.5">
            <HardDrive className="size-3" /> {formatBytes(disk.disk_free)} free
          </Badge>
        )}
        <Button variant="outline" size="sm" onClick={() => api.openFolder("models")}>
          <FolderOpen /> Open folder
        </Button>
      </PageHeader>
      <div className="mx-auto w-full max-w-5xl space-y-4 p-4">
        {isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="h-64 w-full rounded-xl" />)}
        {data?.models.map((m) => (
          <ModelCard key={m.id} model={m} />
        ))}
      </div>
    </div>
  )
}

function ModelCard({ model }: { model: ModelInfo }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-lg">
          {model.name}
          {model.installed && (
            <Badge className="gap-1">
              <CheckCircle2 className="size-3" /> Installed
            </Badge>
          )}
          {model.tags.map((t) => (
            <Badge key={t} variant="secondary">
              {t}
            </Badge>
          ))}
        </CardTitle>
        <CardDescription className="max-w-3xl">{model.description}</CardDescription>
        <CardAction className="flex items-center gap-1">
          <Tooltip>
            <TooltipTrigger asChild>
              <Badge variant="outline" className="gap-1">
                <Scale className="size-3" /> {model.license.split(" (")[0]}
              </Badge>
            </TooltipTrigger>
            <TooltipContent>{model.license}</TooltipContent>
          </Tooltip>
          <Button variant="ghost" size="icon-sm" asChild>
            <a href={model.homepage} target="_blank" rel="noreferrer" aria-label="Model page">
              <ExternalLink />
            </a>
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-2">
        <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Variants</h3>
        <div className="divide-y rounded-lg border">
          {model.variants.map((v) => (
            <TargetRow
              key={v.id}
              modelId={model.id}
              target={`variant:${v.id}`}
              name={v.name}
              description={v.description}
              note={v.note}
              installed={v.installed}
              sizeTotal={v.size_total}
              sizeMissing={v.size_missing}
              initialTask={v.task}
            />
          ))}
        </div>
        {model.addons.length > 0 && (
          <>
            <h3 className="pt-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Add-ons</h3>
            <div className="divide-y rounded-lg border">
              {model.addons.map((a) => (
                <TargetRow
                  key={a.id}
                  modelId={model.id}
                  target={`addon:${a.id}`}
                  name={a.name}
                  description={a.description}
                  installed={a.installed}
                  sizeTotal={a.size_total}
                  sizeMissing={a.installed ? 0 : a.size_total}
                  initialTask={a.task}
                />
              ))}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}

interface RowProps {
  modelId: string
  target: string
  name: string
  description: string
  note?: string
  installed: boolean
  sizeTotal: number
  sizeMissing: number
  initialTask: DownloadTask | null
}

function TargetRow({ modelId, target, name, description, note, installed, sizeTotal, sizeMissing, initialTask }: RowProps) {
  const qc = useQueryClient()
  const live = useLive((s) => Object.values(s.downloads).find((d) => d.model_id === modelId && d.target === target && (d.state === "downloading" || d.state === "queued")))
  const task = live ?? (initialTask && (initialTask.state === "downloading" || initialTask.state === "queued") ? initialTask : null)
  const [confirm, setConfirm] = useState(false)

  const start = useMutation({
    mutationFn: () => api.download(modelId, target),
    onSuccess: (t) => useLive.setState((s) => ({ downloads: { ...s.downloads, [t.id]: t } })),
    onError: (e) => toast.error("Download failed to start", { description: e.message }),
  })
  const cancel = useMutation({ mutationFn: (id: string) => api.cancelDownload(id) })
  const remove = useMutation({
    mutationFn: () => api.deleteModel(modelId, target),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["models"] })
      toast.success(r.removed.length ? `Removed ${r.removed.length} file(s)` : "Nothing removed (files are shared with another installed variant)")
    },
    onError: (e) => toast.error(e.message),
  })
  const shared = sizeTotal - sizeMissing

  return (
    <div className="flex flex-col gap-3 p-3 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{name}</span>
          {installed && <CheckCircle2 className="size-4 text-emerald-500" />}
          {note && (
            <Badge variant="outline" className="text-[10px]">
              {note}
            </Badge>
          )}
        </div>
        <p className="text-sm text-muted-foreground">{description}</p>
        {task && (
          <div className="space-y-1 pt-2">
            <Progress value={pct(task.bytes_done, task.bytes_total)} className="h-1.5" />
            <div className="flex justify-between gap-2 text-xs text-muted-foreground tabular-nums">
              <span className="truncate">
                {task.state === "queued" ? "Queued…" : task.current_file || "Preparing…"}
              </span>
              <span className="shrink-0">
                {formatBytes(task.bytes_done)} / {formatBytes(task.bytes_total)} · {formatBytes(task.speed)}/s · {formatDuration(task.eta)} left
              </span>
            </div>
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <span className="text-right text-xs text-muted-foreground tabular-nums">
          {formatBytes(sizeTotal)}
          {!installed && shared > 0 && <span className="block">{formatBytes(sizeMissing)} to download</span>}
        </span>
        {task ? (
          <Button variant="outline" size="sm" onClick={() => cancel.mutate(task.id)} disabled={cancel.isPending}>
            <X /> Cancel
          </Button>
        ) : installed ? (
          <Button variant="ghost" size="sm" onClick={() => setConfirm(true)} disabled={remove.isPending}>
            {remove.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />} Delete
          </Button>
        ) : (
          <Button size="sm" onClick={() => start.mutate()} disabled={start.isPending}>
            {start.isPending ? <Loader2 className="animate-spin" /> : <Download />} Download
          </Button>
        )}
      </div>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {name}?</AlertDialogTitle>
            <AlertDialogDescription>
              Frees up to {formatBytes(sizeTotal)}. Files still needed by another installed variant (e.g. the shared text encoder) are kept. You can
              download it again at any time.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => remove.mutate()}>
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
