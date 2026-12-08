import { useInfiniteQuery } from "@tanstack/react-query"
import { FolderOpen, Heart, ImageIcon, Loader2, Search } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { ImageViewer } from "@/components/image-viewer"
import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Toggle } from "@/components/ui/toggle"
import { api, thumbUrl } from "@/lib/api"
import { useImageActions, useModels } from "@/lib/queries"
import type { ImageRecord } from "@/lib/types"
import { cn } from "@/lib/utils"

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export default function GalleryPage() {
  const [search, setSearch] = useState("")
  const [model, setModel] = useState("all")
  const [favorites, setFavorites] = useState(false)
  const q = useDebounced(search.trim(), 300)
  const { data: models } = useModels()
  const [viewer, setViewer] = useState<number | null>(null)

  const query = useInfiniteQuery({
    queryKey: ["images", q, model, favorites],
    queryFn: ({ pageParam }) => api.images({ q, model: model === "all" ? undefined : model, favorite: favorites, cursor: pageParam, limit: 60 }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  })
  const items = useMemo(() => query.data?.pages.flatMap((p) => p.items) ?? [], [query.data])

  const sentinel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = sentinel.current
    if (!el) return
    const io = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && query.hasNextPage && !query.isFetchingNextPage) query.fetchNextPage()
      },
      { rootMargin: "800px" },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [query])

  return (
    <div className="flex min-h-svh flex-col">
      <PageHeader title="Gallery" description={`${items.length}${query.hasNextPage ? "+" : ""} images`}>
        <Button variant="outline" size="sm" onClick={() => api.openFolder("outputs")}>
          <FolderOpen /> Open folder
        </Button>
      </PageHeader>
      <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search prompts or seed…" className="pl-8" />
        </div>
        <Select value={model} onValueChange={setModel}>
          <SelectTrigger className="w-56">
            <SelectValue />
          </SelectTrigger>
          <SelectContent position="popper">
            <SelectItem value="all">All models</SelectItem>
            {models?.models.map((m) => (
              <SelectItem key={m.id} value={m.id}>
                {m.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Toggle variant="outline" pressed={favorites} onPressedChange={setFavorites} aria-label="Favourites only">
          <Heart className={cn(favorites && "fill-primary text-primary")} /> Favourites
        </Toggle>
      </div>

      {query.isLoading ? (
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="animate-spin text-muted-foreground" />
        </div>
      ) : items.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 text-muted-foreground">
          <ImageIcon className="size-12 opacity-40" />
          <p className="text-sm">{q || favorites || model !== "all" ? "No images match your filters." : "No images yet — go make some!"}</p>
        </div>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-2 p-4">
          {items.map((img, i) => (
            <Tile key={img.id} img={img} onOpen={() => setViewer(i)} />
          ))}
        </div>
      )}
      <div ref={sentinel} className="flex h-16 items-center justify-center">
        {query.isFetchingNextPage && <Loader2 className="animate-spin text-muted-foreground" />}
      </div>
      <ImageViewer images={items} index={viewer} onIndexChange={setViewer} />
    </div>
  )
}

function Tile({ img, onOpen }: { img: ImageRecord; onOpen: () => void }) {
  const { favorite } = useImageActions()
  return (
    <div className="group relative aspect-square overflow-hidden rounded-lg bg-muted">
      <button onClick={onOpen} className="size-full focus-visible:outline-none">
        <img src={thumbUrl(img.id)} alt={img.prompt} loading="lazy" className="size-full object-cover transition duration-300 group-hover:scale-[1.03]" />
      </button>
      <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent p-2 pt-8 opacity-0 transition group-hover:opacity-100">
        <p className="line-clamp-2 text-xs text-white">{img.prompt}</p>
      </div>
      <button
        onClick={() => favorite.mutate(img)}
        className={cn(
          "absolute top-1.5 right-1.5 rounded-full bg-black/50 p-1.5 text-white transition",
          img.favorite ? "opacity-100" : "opacity-0 group-hover:opacity-100",
        )}
        aria-label="Favourite"
      >
        <Heart className={cn("size-3.5", img.favorite && "fill-current text-pink-400")} />
      </button>
    </div>
  )
}
