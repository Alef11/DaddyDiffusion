import { Cpu } from "lucide-react"
import { NavLink } from "react-router"
import { SidebarMenuButton } from "@/components/ui/sidebar"
import { cn } from "@/lib/utils"
import { useLive } from "@/lib/live"

const LABEL = {
  ready: "Engine ready",
  starting: "Engine starting…",
  crashed: "Engine crashed",
  stopped: "Engine stopped",
} as const

export function EngineBadge() {
  const connected = useLive((s) => s.connected)
  const engine = useLive((s) => s.engine)
  const state = connected ? (engine?.state ?? "starting") : "stopped"
  const label = connected ? LABEL[state] : "Backend offline"
  return (
    <SidebarMenuButton asChild tooltip={label}>
      <NavLink to="/system">
        <Cpu />
        <span className="flex-1">{label}</span>
        <span
          className={cn(
            "size-2 rounded-full",
            state === "ready" && "bg-emerald-500",
            state === "starting" && "animate-pulse bg-amber-500",
            (state === "crashed" || state === "stopped") && "bg-red-500",
          )}
        />
      </NavLink>
    </SidebarMenuButton>
  )
}
