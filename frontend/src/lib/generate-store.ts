import { create } from "zustand"
import { persist } from "zustand/middleware"
import type { GenDefaults, ImageRecord, ModelInfo } from "./types"

export interface GenForm {
  model_id: string
  variant_id: string
  addon_id: string | null
  prompt: string
  negative_prompt: string
  width: number
  height: number
  steps: number
  cfg: number
  sampler: string
  scheduler: string
  seed: number
  random_seed: boolean
  batch_count: number
}

interface GenStore extends GenForm {
  set: (patch: Partial<GenForm>) => void
  applyDefaults: (d: GenDefaults, opts?: { keepSize?: boolean }) => void
  reuse: (img: ImageRecord) => void
}

const initial: GenForm = {
  model_id: "",
  variant_id: "",
  addon_id: null,
  prompt: "",
  negative_prompt: "",
  width: 1024,
  height: 1024,
  steps: 8,
  cfg: 1,
  sampler: "euler",
  scheduler: "simple",
  seed: 0,
  random_seed: true,
  batch_count: 1,
}

export const useGenStore = create<GenStore>()(
  persist(
    (set) => ({
      ...initial,
      set: (patch) => set(patch),
      applyDefaults: (d, opts) =>
        set((s) => ({
          steps: d.steps,
          cfg: d.cfg,
          sampler: d.sampler,
          scheduler: d.scheduler,
          negative_prompt: d.negative_prompt || (s.negative_prompt.trim() ? s.negative_prompt : ""),
          ...(opts?.keepSize ? {} : { width: d.width, height: d.height }),
        })),
      reuse: (img) =>
        set({
          model_id: img.model_id,
          variant_id: img.variant_id,
          addon_id: img.addon_id,
          prompt: img.prompt,
          negative_prompt: img.negative_prompt,
          width: img.width,
          height: img.height,
          steps: img.steps,
          cfg: img.cfg,
          sampler: img.sampler,
          scheduler: img.scheduler,
          seed: img.seed,
          random_seed: false,
          batch_count: 1,
        }),
    }),
    { name: "dd-generate", version: 1 },
  ),
)

/** Effective defaults for a model + variant + optional add-on. */
export function defaultsFor(model: ModelInfo, variantId: string, addonId: string | null): GenDefaults {
  const addon = addonId ? model.addons.find((a) => a.id === addonId) : undefined
  if (addon) return addon.defaults
  const variant = model.variants.find((v) => v.id === variantId)
  return variant?.defaults ?? model.defaults
}
