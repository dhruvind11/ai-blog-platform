import { lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router'
import { useAuth } from '@/context/auth'
import { AppLayout } from '@/layouts/AppLayout'
import { SignIn } from '@/pages/SignIn'

const Dashboard = lazy(() => import('@/pages/Dashboard'))
const Topics = lazy(() => import('@/pages/Topics'))
const ResearchLibrary = lazy(() => import('@/pages/ResearchLibrary'))
const Writer = lazy(() => import('@/pages/Writer'))
const Blogs = lazy(() => import('@/pages/Blogs'))
const SeoStudio = lazy(() => import('@/pages/SeoStudio'))
const PlatformStudio = lazy(() => import('@/pages/PlatformStudio'))
const ImageStudio = lazy(() => import('@/pages/ImageStudio'))
const ExportStudio = lazy(() => import('@/pages/ExportStudio'))
const Tracker = lazy(() => import('@/pages/Tracker'))
const Backlinks = lazy(() => import('@/pages/Backlinks'))
const Analytics = lazy(() => import('@/pages/Analytics'))
const Usage = lazy(() => import('@/pages/Usage'))
const AiSettings = lazy(() => import('@/pages/AiSettings'))
const Account = lazy(() => import('@/pages/Account'))

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <div className="grid min-h-svh place-items-center text-sm text-muted-foreground">Loading…</div>
  if (!user) return <SignIn />
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="topics" element={<Topics />} />
        <Route path="research" element={<ResearchLibrary />} />
        <Route path="research/:id" element={<ResearchLibrary />} />
        <Route path="writer" element={<Writer />} />
        <Route path="blogs" element={<Blogs />} />
        <Route path="seo" element={<SeoStudio />} />
        <Route path="platforms" element={<PlatformStudio />} />
        <Route path="images" element={<ImageStudio />} />
        <Route path="export" element={<ExportStudio />} />
        <Route path="tracker" element={<Tracker />} />
        <Route path="backlinks" element={<Backlinks />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="usage" element={<Usage />} />
        <Route path="ai-settings" element={<AiSettings />} />
        <Route path="account" element={<Account />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
