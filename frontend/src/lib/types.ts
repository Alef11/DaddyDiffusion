export interface GenDefaults {
  steps: number
  cfg: number
  sampler: string
  scheduler: string
  width: number
  height: number
  negative_prompt: string
}

export interface DownloadTask {
  id: string
  model_id: string
  target: string
  state: "queued" | "downloading" | "completed" | "failed" | "cancelled"
  bytes_done: number
  bytes_total: number
  current_file: string
  speed: number
  eta: number | null
  error: string
}

export interface ModelFileInfo {
  key: string
  filename: string
  repo: string
  size: number
  installed: boolean
}

export interface VariantInfo {
  id: string
  name: string
  description: string
  note: string
  installed: boolean
  size_total: number
  size_missing: number
  files: ModelFileInfo[]
  defaults: GenDefaults | null
  fixed_steps: boolean
  task: DownloadTask | null
}

export interface AddonInfo {
  id: string
  name: string
  description: string
  installed: boolean
  size_total: number
  defaults: GenDefaults
  task: DownloadTask | null
}

export interface ModelInfo {
  id: string
  name: string
  family: string
  description: string
  license: string
  homepage: string
  tags: string[]
  defaults: GenDefaults
  presets: { label: string; width: number; height: number }[]
  variants: VariantInfo[]
  addons: AddonInfo[]
  installed: boolean
}

export interface ModelsResponse {
  models: ModelInfo[]
  samplers: string[]
  schedulers: string[]
}

export interface GenerateRequest {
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
  batch_count: number
}

export interface ImageRecord {
  id: string
  created_at: string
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
  duration_ms: number
  favorite: boolean
}

export interface Job {
  id: string
  request: GenerateRequest
  state: "queued" | "running" | "completed" | "failed" | "cancelled"
  index: number
  step: number
  total_steps: number
  stage: string
  error: string
  images: ImageRecord[]
  created_at: number
  started_at: number | null
  finished_at: number | null
}

export interface EngineStatus {
  state: "stopped" | "starting" | "ready" | "crashed"
  error: string
  port: number
  restarts: number
}

export interface GpuSample {
  index: number
  util: number
  vram_used: number
  vram_total: number
  temp: number | null
  power: number | null
  power_limit: number | null
  clock_sm: number | null
  fan: number | null
}

export interface SystemSample {
  t: number
  cpu: number
  ram_used: number
  ram_total: number
  disk_free: number
  disk_total: number
  gpus: GpuSample[]
}

export interface SystemInfo {
  static: {
    gpus: { index: number; name: string; vram_total: number }[]
    cpu_name: string
    cpu_cores: number
    cpu_threads: number
    ram_total: number
    os: string
    nvml: boolean
  }
  history: SystemSample[]
  engine: EngineStatus
  engine_info: Record<string, unknown> | null
  engine_log: string[]
  gallery: { count: number; bytes: number; free: number }
  paths: { data: string; models: string; outputs: string }
  version: string
}

export interface Settings {
  data_dir: string
  hf_token: string
  hf_token_set: boolean
  fast_mode: boolean
  vram_mode: "auto" | "high" | "low"
  unload_when_idle: boolean
  port: number
  open_browser: boolean
  download_connections: number
  active_data_dir: string
  restart_required: boolean
  engine_restarting?: boolean
}
