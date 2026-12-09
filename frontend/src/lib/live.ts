import { QueryClient } from "@tanstack/react-query"
import { useEffect } from "react"
import { toast } from "sonner"
import { create } from "zustand"
import type { DownloadTask, EngineStatus, Job, SystemSample } from "./types"

export const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } },
})

const MAX_SAMPLES = 300

interface LiveState {
  connected: boolean
  engine: EngineStatus | null
  jobs: Record<string, Job>
  previews: Record<string, string>
  downloads: Record<string, DownloadTask>
  samples: SystemSample[]
  engineLog: string[]
}

export const useLive = create<LiveState>(() => ({
  connected: false,
  engine: null,
  jobs: {},
  previews: {},
  downloads: {},
  samples: [],
  engineLog: [],
}))

type Msg = { type: string; data: any }

function handle(msg: Msg) {
  const s = useLive.getState()
  switch (msg.type) {
    case "hello": {
      const jobs: Record<string, Job> = {}
      for (const j of msg.data.jobs as Job[]) jobs[j.id] = j
      const downloads: Record<string, DownloadTask> = {}
      for (const d of msg.data.downloads as DownloadTask[]) downloads[d.id] = d
      useLive.setState({ engine: msg.data.engine, jobs, downloads, samples: msg.data.system ? [msg.data.system] : s.samples })
      break
    }
    case "engine.status":
      useLive.setState({ engine: msg.data })
      if (msg.data.state === "ready") queryClient.invalidateQueries({ queryKey: ["models"] })
      break
    case "engine.log":
      useLive.setState({ engineLog: [...s.engineLog.slice(-499), msg.data] })
      break
    case "job.update": {
      const job = msg.data as Job
      const prev = s.jobs[job.id]
      useLive.setState({ jobs: { ...s.jobs, [job.id]: job } })
      if (prev?.state !== job.state) {
        if (job.state === "failed") toast.error("Generation failed", { description: job.error, duration: 10000 })
        if (job.state !== "running" && job.state !== "queued") {
          const { [job.id]: _, ...rest } = useLive.getState().previews
          useLive.setState({ previews: rest })
        }
      }
      break
    }
    case "job.progress": {
      const job = s.jobs[msg.data.id]
      if (job) {
        useLive.setState({
          jobs: { ...s.jobs, [job.id]: { ...job, step: msg.data.step, total_steps: msg.data.total_steps, index: msg.data.index, stage: "Sampling" } },
        })
      }
      break
    }
    case "job.preview":
      useLive.setState({ previews: { ...s.previews, [msg.data.id]: msg.data.image } })
      break
    case "download.update": {
      const d = msg.data as DownloadTask
      const prev = s.downloads[d.id]
      useLive.setState({ downloads: { ...s.downloads, [d.id]: d } })
      if (prev?.state !== d.state) {
        if (d.state === "completed") toast.success("Download complete")
        if (d.state === "failed") toast.error("Download failed", { description: d.error, duration: 10000 })
      }
      break
    }
    case "models.changed":
      queryClient.invalidateQueries({ queryKey: ["models"] })
      break
    case "gallery.added":
    case "gallery.deleted":
      queryClient.invalidateQueries({ queryKey: ["images"] })
      queryClient.invalidateQueries({ queryKey: ["recent"] })
      break
    case "system.sample":
      useLive.setState({ samples: [...s.samples.slice(-(MAX_SAMPLES - 1)), msg.data] })
      break
  }
}

/** Keeps one websocket to the backend open for the app's lifetime. */
export function useLiveSocket() {
  useEffect(() => {
    let ws: WebSocket | null = null
    let closed = false
    let retry: ReturnType<typeof setTimeout>

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws"
      ws = new WebSocket(`${proto}://${location.host}/api/ws`)
      ws.onopen = () => {
        useLive.setState({ connected: true })
        queryClient.invalidateQueries()
      }
      ws.onmessage = (e) => handle(JSON.parse(e.data))
      ws.onclose = () => {
        useLive.setState({ connected: false })
        if (!closed) retry = setTimeout(connect, 1500)
      }
    }
    connect()
    return () => {
      closed = true
      clearTimeout(retry)
      ws?.close()
    }
  }, [])
}

export function useActiveJobs(): Job[] {
  const jobs = useLive((s) => s.jobs)
  return Object.values(jobs)
    .filter((j) => j.state === "queued" || j.state === "running")
    .sort((a, b) => a.created_at - b.created_at)
}
