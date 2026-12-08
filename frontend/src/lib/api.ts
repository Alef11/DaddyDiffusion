import type {
  DownloadTask,
  GenerateRequest,
  ImageRecord,
  Job,
  ModelsResponse,
  Settings,
  SystemInfo,
} from "./types"

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
  })
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (typeof body.detail === "string") msg = body.detail
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("\n")
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) })

export interface ImageQuery {
  q?: string
  model?: string
  favorite?: boolean
  cursor?: string | null
  limit?: number
}

export const api = {
  health: () => request<{ status: string; version: string }>("/health"),
  models: () => request<ModelsResponse>("/models"),
  download: (modelId: string, target: string) => request<DownloadTask>(`/models/${modelId}/download`, json("POST", { target })),
  cancelDownload: (taskId: string) => request<{ ok: boolean }>(`/downloads/${taskId}/cancel`, json("POST")),
  deleteModel: (modelId: string, target: string) =>
    request<{ removed: string[] }>(`/models/${modelId}?target=${encodeURIComponent(target)}`, json("DELETE")),

  generate: (req: GenerateRequest) => request<Job>("/generate", json("POST", req)),
  queue: () => request<Job[]>("/queue"),
  cancelJob: (id: string) => request<{ ok: boolean }>(`/queue/${id}/cancel`, json("POST")),

  images: (q: ImageQuery) => {
    const p = new URLSearchParams()
    if (q.q) p.set("q", q.q)
    if (q.model) p.set("model", q.model)
    if (q.favorite) p.set("favorite", "true")
    if (q.cursor) p.set("cursor", q.cursor)
    p.set("limit", String(q.limit ?? 60))
    return request<{ items: ImageRecord[]; next_cursor: string | null }>(`/images?${p}`)
  },
  setFavorite: (id: string, favorite: boolean) => request<ImageRecord>(`/images/${id}`, json("PATCH", { favorite })),
  deleteImage: (id: string) => request<{ ok: boolean }>(`/images/${id}`, json("DELETE")),

  system: () => request<SystemInfo>("/system"),
  freeVram: () => request<{ ok: boolean }>("/system/free-vram", json("POST")),
  restartEngine: () => request<{ ok: boolean }>("/system/restart-engine", json("POST")),
  openFolder: (which: "outputs" | "models" | "data" | "logs") => request<{ ok: boolean }>("/system/open-folder", json("POST", { which })),

  settings: () => request<Settings>("/settings"),
  saveSettings: (patch: Partial<Settings>) => request<Settings>("/settings", json("PUT", patch)),
}

export const imageUrl = (id: string) => `/api/images/${id}/file`
export const thumbUrl = (id: string) => `/api/images/${id}/thumb`
export const downloadUrl = (id: string) => `/api/images/${id}/file?download=true`
