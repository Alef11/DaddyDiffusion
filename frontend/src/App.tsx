import { Route, Routes } from "react-router"
import { AppSidebar } from "@/components/app-sidebar"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { useLiveSocket } from "@/lib/live"
import GalleryPage from "@/pages/gallery"
import GeneratePage from "@/pages/generate"
import ModelsPage from "@/pages/models"
import SettingsPage from "@/pages/settings"
import SystemPage from "@/pages/system"

export default function App() {
  useLiveSocket()
  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <Routes>
          <Route path="/" element={<GeneratePage />} />
          <Route path="/gallery" element={<GalleryPage />} />
          <Route path="/models" element={<ModelsPage />} />
          <Route path="/system" element={<SystemPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<GeneratePage />} />
        </Routes>
      </SidebarInset>
    </SidebarProvider>
  )
}
