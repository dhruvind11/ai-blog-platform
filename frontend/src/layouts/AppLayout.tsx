import {
  BarChart3Icon,
  CoinsIcon,
  FileTextIcon,
  ImageIcon,
  LayoutDashboardIcon,
  LibraryIcon,
  LightbulbIcon,
  LinkIcon,
  LogOutIcon,
  MenuIcon,
  PackageIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  PenLineIcon,
  SearchCheckIcon,
  SendIcon,
  Share2Icon,
  SlidersHorizontalIcon,
  UserIcon,
  type LucideIcon,
} from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { BrandMark } from '@/components/Brand'
import { ThemeToggle } from '@/components/ThemeToggle'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/context/auth'
import { cn } from '@/lib/utils'

const NAV: { group: string; items: { to: string; label: string; icon: LucideIcon }[] }[] = [
  { group: '', items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboardIcon }] },
  {
    group: 'Create',
    items: [
      { to: '/topics', label: 'Topic Research', icon: LightbulbIcon },
      { to: '/research', label: 'Research Library', icon: LibraryIcon },
      { to: '/writer', label: 'AI Blog Writer', icon: PenLineIcon },
      { to: '/blogs', label: 'All Blogs', icon: FileTextIcon },
    ],
  },
  {
    group: 'Prepare',
    items: [
      { to: '/seo', label: 'SEO Studio', icon: SearchCheckIcon },
      { to: '/platforms', label: 'Platform Content Studio', icon: Share2Icon },
      { to: '/images', label: 'Image Prompt Studio', icon: ImageIcon },
      { to: '/export', label: 'Export & Publishing', icon: PackageIcon },
    ],
  },
  {
    group: 'Track',
    items: [
      { to: '/tracker', label: 'Publishing Tracker', icon: SendIcon },
      { to: '/backlinks', label: 'Backlink Manager', icon: LinkIcon },
      { to: '/analytics', label: 'Analytics', icon: BarChart3Icon },
      { to: '/usage', label: 'AI Usage & Costs', icon: CoinsIcon },
    ],
  },
  {
    group: 'Settings',
    items: [
      { to: '/ai-settings', label: 'AI Settings', icon: SlidersHorizontalIcon },
      { to: '/account', label: 'Users & Account', icon: UserIcon },
    ],
  },
]

const COLLAPSED_KEY = 'sidebar-collapsed'

export function AppLayout() {
  const { user, signOut } = useAuth()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === '1')
  const title = NAV.flatMap((section) => section.items).find(({ to }) => (to === '/' ? pathname === '/' : pathname.startsWith(to)))?.label
  const today = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })
  const name = user?.full_name || user?.email || ''

  useEffect(() => {
    window.scrollTo({ top: 0 })
  }, [pathname])

  const toggle = () => {
    localStorage.setItem(COLLAPSED_KEY, collapsed ? '0' : '1')
    setCollapsed(!collapsed)
  }
  // Collapsing applies to the desktop sidebar only. The mobile drawer always shows labels.
  const wide = collapsed && 'lg:hidden'

  return (
    <div className="flex min-h-svh bg-frame">
      <a href="#main" className="sr-only z-50 bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Skip to content
      </a>
      {open && <div className="fixed inset-0 z-40 bg-black/40 lg:hidden" onClick={() => setOpen(false)} aria-hidden />}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 flex h-svh w-64 shrink-0 flex-col border-r bg-sidebar transition-[translate,visibility,width] duration-200',
          'lg:visible lg:sticky lg:top-0 lg:z-auto lg:translate-x-0 lg:border-r-0',
          collapsed ? 'lg:w-16' : 'lg:w-[232px]',
          open ? 'visible translate-x-0' : 'invisible -translate-x-full',
        )}
      >
        <div className={cn('flex h-14 shrink-0 items-center gap-2.5 px-4', collapsed && 'lg:justify-center lg:px-0')}>
          <BrandMark />
          <div className={cn('min-w-0 leading-tight', wide)}>
            <p className="font-heading text-[15px] font-bold">Blog Platform</p>
            <p className="truncate text-xs text-muted-foreground">Research, write, publish</p>
          </div>
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-5 overflow-y-auto px-2.5 pt-3 pb-4 [scrollbar-width:thin]">
          {NAV.map(({ group, items }) => (
            <div key={group} className="flex flex-col gap-0.5">
              {group && <p className={cn('px-2.5 pb-1 text-xs text-muted-foreground', wide)}>{group}</p>}
              {items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  title={collapsed ? label : undefined}
                  aria-label={label}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      'group flex h-9 shrink-0 items-center gap-3 px-3 text-[13.5px] font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-sidebar-ring',
                      collapsed && 'lg:justify-center lg:px-0',
                      isActive
                        ? 'bg-sidebar-accent text-sidebar-accent-foreground [&_svg]:text-primary'
                        : 'text-sidebar-foreground hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground',
                    )
                  }
                >
                  <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className={cn('truncate', wide)}>{label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <button
          type="button"
          onClick={toggle}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className={cn(
            'mx-2.5 mb-3 hidden h-9 items-center gap-3 px-3 text-sm text-muted-foreground outline-none hover:bg-sidebar-accent/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring lg:flex',
            collapsed && 'justify-center px-0',
          )}
        >
          {collapsed ? <PanelLeftOpenIcon className="size-4" /> : <PanelLeftCloseIcon className="size-4" />}
          {!collapsed && 'Collapse'}
        </button>
      </aside>

      {/* The top bar sits on the frame, and the page is a sheet inset from its edges. */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center gap-2 bg-frame px-3 lg:pr-2 lg:pl-0">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
            <MenuIcon />
          </Button>
          <div className="min-w-0 flex-1 text-sm">
            <p className="truncate font-semibold lg:hidden">{title ?? 'Blog Platform'}</p>
            <p className="hidden truncate text-muted-foreground lg:block">{today}</p>
          </div>
          <ThemeToggle />
          <div className="flex items-center gap-2.5 border-l pl-3">
            <span className="grid size-7 shrink-0 place-items-center bg-primary text-xs font-semibold text-primary-foreground uppercase" aria-hidden>
              {name.charAt(0)}
            </span>
            <div className="hidden max-w-44 text-sm leading-tight sm:block">
              <p className="truncate font-medium">{name}</p>
              <p className="text-xs text-muted-foreground capitalize">{user?.role}</p>
            </div>
            <Button variant="ghost" size="icon" aria-label="Sign out" title="Sign out" onClick={signOut}>
              <LogOutIcon />
            </Button>
          </div>
        </header>
        <div className="flex min-w-0 flex-1 flex-col bg-background lg:mr-2 lg:mb-2 lg:border">
          <main id="main" className="mx-auto w-full max-w-[1440px] min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
            <Suspense fallback={<Skeleton className="h-64 w-full" />}>
              <Outlet />
            </Suspense>
          </main>
        </div>
      </div>
    </div>
  )
}
