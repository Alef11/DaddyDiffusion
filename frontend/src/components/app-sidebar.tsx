import { Activity, Boxes, Images, Moon, Settings, Sparkles, Sun, Wand2 } from "lucide-react"
import { useTheme } from "next-themes"
import { NavLink, useLocation } from "react-router"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/components/ui/sidebar"
import { useActiveJobs, useLive } from "@/lib/live"
import { formatBytes, pct } from "@/lib/format"
import { EngineBadge } from "./engine-badge"

const NAV = [
  { to: "/", label: "Generate", icon: Wand2 },
  { to: "/gallery", label: "Gallery", icon: Images },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/system", label: "System", icon: Activity },
  { to: "/settings", label: "Settings", icon: Settings },
]

export function AppSidebar() {
  const { pathname } = useLocation()
  const active = useActiveJobs()
  const downloads = useLive((s) => Object.values(s.downloads).filter((d) => d.state === "downloading" || d.state === "queued").length)
  const { resolvedTheme, setTheme } = useTheme()

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <NavLink to="/">
                <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <Sparkles className="size-4" />
                </div>
                <div className="grid flex-1 text-left leading-tight">
                  <span className="truncate font-semibold">DaddyDiffusion</span>
                  <span className="truncate text-xs text-muted-foreground">local image studio</span>
                </div>
              </NavLink>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              {NAV.map((item) => {
                const isActive = item.to === "/" ? pathname === "/" : pathname.startsWith(item.to)
                const badge = item.to === "/" ? active.length : item.to === "/models" ? downloads : 0
                return (
                  <SidebarMenuItem key={item.to}>
                    <SidebarMenuButton asChild isActive={isActive} tooltip={item.label}>
                      <NavLink to={item.to}>
                        <item.icon />
                        <span>{item.label}</span>
                      </NavLink>
                    </SidebarMenuButton>
                    {badge > 0 && <SidebarMenuBadge>{badge}</SidebarMenuBadge>}
                  </SidebarMenuItem>
                )
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <VramMini />
        <SidebarMenu>
          <SidebarMenuItem>
            <EngineBadge />
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Toggle theme" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
              {resolvedTheme === "dark" ? <Sun /> : <Moon />}
              <span>{resolvedTheme === "dark" ? "Light mode" : "Dark mode"}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

function VramMini() {
  const gpu = useLive((s) => s.samples[s.samples.length - 1]?.gpus[0])
  if (!gpu) return null
  const p = pct(gpu.vram_used, gpu.vram_total)
  return (
    <div className="space-y-1 px-2 pb-1 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
      <div className="flex justify-between">
        <span>VRAM</span>
        <span className="tabular-nums">
          {formatBytes(gpu.vram_used)} / {formatBytes(gpu.vram_total, 0)}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary transition-[width] duration-700" style={{ width: `${p}%` }} />
      </div>
      <div className="flex justify-between">
        <span>GPU</span>
        <span className="tabular-nums">{gpu.util}%{gpu.temp != null && ` · ${gpu.temp}°C`}</span>
      </div>
    </div>
  )
}
