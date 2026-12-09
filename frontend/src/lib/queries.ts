import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { api } from "./api"
import type { ImageRecord, ModelInfo } from "./types"

export function useModels() {
  return useQuery({ queryKey: ["models"], queryFn: api.models, staleTime: 30_000 })
}

export function useModelLookup() {
  const { data } = useModels()
  return (id: string): ModelInfo | undefined => data?.models.find((m) => m.id === id)
}

export function useImageActions() {
  const qc = useQueryClient()
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["images"] })
    qc.invalidateQueries({ queryKey: ["recent"] })
  }
  const favorite = useMutation({
    mutationFn: (img: ImageRecord) => api.setFavorite(img.id, !img.favorite),
    onSuccess: refresh,
    onError: (e) => toast.error(String(e.message)),
  })
  const remove = useMutation({
    mutationFn: (img: ImageRecord) => api.deleteImage(img.id),
    onSuccess: () => {
      refresh()
      toast.success("Image deleted")
    },
    onError: (e) => toast.error(String(e.message)),
  })
  return { favorite, remove }
}
