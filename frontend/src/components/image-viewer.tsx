import { ChevronLeft, ChevronRight, Copy, Download, Heart, RotateCcw, Trash2 } from "lucide-react"
import { useEffect, useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"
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
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { downloadUrl, imageUrl, thumbUrl } from "@/lib/api"
import { formatDate, formatDuration } from "@/lib/format"
import { useGenStore } from "@/lib/generate-store"
import { useImageActions, useModelLookup } from "@/lib/queries"
import type { ImageRecord } from "@/lib/types"
import { cn } from "@/lib/utils"

interface Props {
  images: ImageRecord[]
  index: number | null
  onIndexChange: (i: number | null) => void
}

export function ImageViewer({ images, index, onIndexChange }: Props) {
  const img = index != null ? images[index] : undefined
  const open = img != null
  const navigate = useNavigate()
  const reuse = useGenStore((s) => s.reuse)
  const lookup = useModelLookup()
  const { favorite, remove } = useImageActions()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => setLoaded(false), [img?.id])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return
      if (e.key === "ArrowLeft" && index! > 0) onIndexChange(index! - 1)
      if (e.key === "ArrowRight" && index! < images.length - 1) onIndexChange(index! + 1)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open, index, images.length, onIndexChange])

  if (!img) return null
  const model = lookup(img.model_id)
  const variant = model?.variants.find((v) => v.id === img.variant_id)
  const addon = model?.addons.find((a) => a.id === img.addon_id)

  const copy = async (text: string, what: string) => {
    await navigator.clipboard.writeText(text)
    toast.success(`${what} copied`)
  }

  return (
    <>
      <Dialog open={open} onOpenChange={(o) => !o && onIndexChange(null)}>
        <DialogContent className="flex h-[92vh] max-w-[96vw] gap-0 overflow-hidden p-0 sm:max-w-[96vw]" showCloseButton>
          <div className="relative flex min-w-0 flex-1 items-center justify-center bg-black/90">
            {!loaded && <img src={thumbUrl(img.id)} alt="" className="absolute max-h-full max-w-full object-contain blur-sm" />}
            <img
              key={img.id}
              src={imageUrl(img.id)}
              alt={img.prompt}
              onLoad={() => setLoaded(true)}
              className={cn("relative max-h-full max-w-full object-contain transition-opacity", loaded ? "opacity-100" : "opacity-0")}
            />
            {index! > 0 && (
              <Button size="icon" variant="secondary" className="absolute left-3 rounded-full opacity-80" onClick={() => onIndexChange(index! - 1)}>
                <ChevronLeft />
              </Button>
            )}
            {index! < images.length - 1 && (
              <Button size="icon" variant="secondary" className="absolute right-3 rounded-full opacity-80" onClick={() => onIndexChange(index! + 1)}>
                <ChevronRight />
              </Button>
            )}
          </div>
          <aside className="flex w-80 shrink-0 flex-col gap-4 overflow-y-auto border-l p-5">
            <div className="space-y-1 pr-6">
              <DialogTitle className="text-sm">{model?.name ?? img.model_id}</DialogTitle>
              <DialogDescription className="text-xs">
                {variant?.name ?? img.variant_id}
                {addon && ` · ${addon.name}`}
              </DialogDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button size="icon" variant="outline" onClick={() => favorite.mutate(img)}>
                    <Heart className={cn(img.favorite && "fill-primary text-primary")} />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Favourite</TooltipContent>
              </Tooltip>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button size="icon" variant="outline" asChild>
                    <a href={downloadUrl(img.id)} download>
                      <Download />
                    </a>
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Download PNG</TooltipContent>
              </Tooltip>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button size="icon" variant="outline" onClick={() => setConfirmDelete(true)}>
                    <Trash2 />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Delete</TooltipContent>
              </Tooltip>
              <Button
                className="flex-1"
                onClick={() => {
                  reuse(img)
                  onIndexChange(null)
                  navigate("/")
                  toast.success("Settings loaded into Generate")
                }}
              >
                <RotateCcw /> Reuse settings
              </Button>
            </div>
            <section className="space-y-1.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-medium text-muted-foreground">Prompt</h3>
                <Button size="icon-xs" variant="ghost" onClick={() => copy(img.prompt, "Prompt")}>
                  <Copy />
                </Button>
              </div>
              <p className="max-h-60 overflow-y-auto rounded-md bg-muted/50 p-2.5 text-sm leading-relaxed whitespace-pre-wrap">{img.prompt}</p>
            </section>
            {img.negative_prompt.trim() && (
              <section className="space-y-1.5">
                <h3 className="text-xs font-medium text-muted-foreground">Negative prompt</h3>
                <p className="rounded-md bg-muted/50 p-2.5 text-sm whitespace-pre-wrap">{img.negative_prompt}</p>
              </section>
            )}
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
              <Meta label="Size" value={`${img.width} × ${img.height}`} />
              <Meta label="Steps" value={img.steps} />
              <Meta label="CFG" value={img.cfg} />
              <Meta label="Time" value={formatDuration(img.duration_ms / 1000)} />
              <Meta label="Sampler" value={img.sampler} />
              <Meta label="Scheduler" value={img.scheduler} />
              <div className="col-span-2">
                <dt className="text-xs text-muted-foreground">Seed</dt>
                <dd className="flex items-center gap-1 font-mono text-sm">
                  {img.seed}
                  <Button size="icon-xs" variant="ghost" onClick={() => copy(String(img.seed), "Seed")}>
                    <Copy />
                  </Button>
                </dd>
              </div>
            </dl>
            <div className="mt-auto flex items-center justify-between text-xs text-muted-foreground">
              <span>{formatDate(img.created_at)}</span>
              {images.length > 1 && (
                <Badge variant="secondary">
                  {index! + 1} / {images.length}
                </Badge>
              )}
            </div>
          </aside>
        </DialogContent>
      </Dialog>
      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this image?</AlertDialogTitle>
            <AlertDialogDescription>The PNG file is removed from disk. This cannot be undone.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                remove.mutate(img)
                const next = images.length <= 1 ? null : Math.min(index!, images.length - 2)
                onIndexChange(next)
              }}
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

function Meta({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate">{value}</dd>
    </div>
  )
}
