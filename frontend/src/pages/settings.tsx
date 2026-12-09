import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { FolderOpen, Loader2, Save } from "lucide-react"
import { useEffect, useState } from "react"
import { toast } from "sonner"
import { PageHeader } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { api } from "@/lib/api"
import type { Settings } from "@/lib/types"

export default function SettingsPage() {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ["settings"], queryFn: api.settings })
  const [draft, setDraft] = useState<Partial<Settings>>({})
  const [token, setToken] = useState("")
  useEffect(() => setDraft({}), [data])

  const save = useMutation({
    mutationFn: (patch: Partial<Settings>) => api.saveSettings(patch),
    onSuccess: (s) => {
      qc.setQueryData(["settings"], s)
      setToken("")
      toast.success("Settings saved", { description: s.engine_restarting ? "The engine is restarting with the new performance options." : undefined })
    },
    onError: (e) => toast.error(e.message),
  })

  if (!data) {
    return (
      <div className="flex min-h-svh flex-col">
        <PageHeader title="Settings" />
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="animate-spin text-muted-foreground" />
        </div>
      </div>
    )
  }
  const v = { ...data, ...draft }
  const dirty = Object.keys(draft).length > 0 || token.length > 0
  const set = (patch: Partial<Settings>) => setDraft((d) => ({ ...d, ...patch }))

  return (
    <div className="flex min-h-svh flex-col">
      <PageHeader title="Settings">
        <Button size="sm" disabled={!dirty || save.isPending} onClick={() => save.mutate({ ...draft, ...(token ? { hf_token: token } : {}) })}>
          {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} Save
        </Button>
      </PageHeader>
      <div className="mx-auto w-full max-w-3xl space-y-4 p-4">
        {data.restart_required && (
          <Alert>
            <AlertTitle>Restart required</AlertTitle>
            <AlertDescription>
              The new data folder is used after you close and reopen DaddyDiffusion. Move your existing <code>models</code> folder there to avoid downloading again.
            </AlertDescription>
          </Alert>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Performance</CardTitle>
            <CardDescription>Changing these restarts the engine (models reload on the next generation).</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <SwitchRow
              label="Fast mode"
              description="Enables FP8 matmul, fp16 accumulation and other speed-ups. Recommended for RTX 40/50 GPUs."
              checked={v.fast_mode}
              onChange={(fast_mode) => set({ fast_mode })}
            />
            <Separator />
            <div className="space-y-3">
              <div>
                <Label>VRAM strategy</Label>
                <p className="text-sm text-muted-foreground">How aggressively models are kept on the GPU.</p>
              </div>
              <RadioGroup value={v.vram_mode} onValueChange={(vram_mode) => set({ vram_mode: vram_mode as Settings["vram_mode"] })} className="grid gap-2 sm:grid-cols-3">
                {[
                  ["auto", "Auto", "Smart swapping between VRAM and RAM (recommended)."],
                  ["high", "Keep in VRAM", "Fastest repeat generations; needs plenty of VRAM."],
                  ["low", "Low VRAM", "Offload aggressively. Use if you hit out-of-memory."],
                ].map(([value, label, desc]) => (
                  <Label key={value} htmlFor={`vram-${value}`} className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 has-data-[state=checked]:border-primary">
                    <RadioGroupItem id={`vram-${value}`} value={value} className="mt-0.5" />
                    <span className="space-y-1">
                      <span className="block font-medium">{label}</span>
                      <span className="block text-xs font-normal text-muted-foreground">{desc}</span>
                    </span>
                  </Label>
                ))}
              </RadioGroup>
            </div>
            <Separator />
            <SwitchRow
              label="Unload models when idle"
              description="Free VRAM after the queue finishes, e.g. if you game on the same PC. Next generation loads models again."
              checked={v.unload_when_idle}
              onChange={(unload_when_idle) => set({ unload_when_idle })}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Downloads</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="token">Hugging Face token (optional)</Label>
              <Input
                id="token"
                type="password"
                autoComplete="off"
                placeholder={data.hf_token_set ? "•••••••• (saved — type to replace)" : "hf_…"}
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">Only needed for gated repositories or if Hugging Face rate-limits anonymous downloads.</p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="conns">Parallel connections per file</Label>
              <Input
                id="conns"
                type="number"
                min={1}
                max={16}
                className="w-24"
                value={v.download_connections}
                onChange={(e) => set({ download_connections: Math.min(16, Math.max(1, Number(e.target.value) || 1)) })}
              />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Storage</CardTitle>
            <CardDescription>Models (10–30 GB each) and your images live here.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-2">
              <Label htmlFor="datadir">Data folder</Label>
              <div className="flex gap-2">
                <Input id="datadir" value={v.data_dir} onChange={(e) => set({ data_dir: e.target.value })} className="font-mono text-xs" />
                <Button variant="outline" onClick={() => api.openFolder("data")}>
                  <FolderOpen /> Open
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                Currently in use: <span className="font-mono">{data.active_data_dir}</span>
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>App</CardTitle>
          </CardHeader>
          <CardContent>
            <SwitchRow label="Open browser on start" description="Opens the web UI automatically when DaddyDiffusion starts." checked={v.open_browser} onChange={(open_browser) => set({ open_browser })} />
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function SwitchRow({ label, description, checked, onChange }: { label: string; description: string; checked: boolean; onChange: (v: boolean) => void }) {
  const id = label.toLowerCase().replace(/\W+/g, "-")
  return (
    <div className="flex items-center justify-between gap-6">
      <div className="space-y-1">
        <Label htmlFor={id}>{label}</Label>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </div>
  )
}
