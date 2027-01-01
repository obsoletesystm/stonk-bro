import { useEffect, useState } from 'react'
import { Outlet, NavLink, useLocation, useMatch } from 'react-router-dom'
import {
  LayoutDashboard,
  Briefcase,
  Search,
  Bell,
  Newspaper,
  Eye,
  Settings as SettingsIcon,
  GraduationCap,
  TrendingUp,
  Menu,
  X,
} from 'lucide-react'
import { useNotifications } from '../lib/useNotifications'

const navigation = [
  { name: 'Dashboard', to: '/', icon: LayoutDashboard },
  { name: 'Portfolio', to: '/portfolio', icon: Briefcase },
  { name: 'Search', to: '/search', icon: Search },
  { name: 'Alerts', to: '/alerts', icon: Bell },
  { name: 'News', to: '/news', icon: Newspaper },
  { name: 'Watch', to: '/watch', icon: Eye },
  { name: 'Learn', to: '/learn', icon: GraduationCap },
  { name: 'Settings', to: '/settings', icon: SettingsIcon },
]

export default function Layout() {
  // Below md the sidebar slides over the page and opens from the top bar
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const unread = useNotifications().data?.unread_count ?? 0
  const symbol = useMatch('/stock/:symbol')?.params.symbol
  const path = pathname.replace(/\/+$/, '') || '/'
  // Company aliases are reached from Settings, and count as part of it
  const aliases = path === '/aliases'
  const title =
    symbol?.toUpperCase() ?? (aliases ? 'Company Aliases' : navigation.find((item) => item.to === path)?.name) ?? 'Page not found'

  useEffect(() => {
    document.title = `${title} - Stonk Bro`
  }, [title])

  useEffect(() => {
    if (!menuOpen) return
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [menuOpen])

  return (
    <div className="flex h-screen bg-gray-100">
      {menuOpen && (
        <div className="fixed inset-0 z-30 bg-black bg-opacity-40 md:hidden" onClick={() => setMenuOpen(false)} />
      )}

      {/* Sidebar */}
      <div
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-white border-r border-gray-200 flex flex-col transform transition-[transform,visibility] md:transition-none md:static md:translate-x-0 ${
          // invisible: the closed menu's links must not be reachable by Tab
          menuOpen ? 'translate-x-0' : '-translate-x-full invisible md:visible'
        }`}
      >
        {/* Logo */}
        <div className="p-6 border-b border-gray-200">
          <div className="flex items-center space-x-3">
            <TrendingUp className="w-8 h-8 text-primary-600" />
            <div>
              <h1 className="text-xl font-bold text-gray-900">Stonk Bro</h1>
              <p className="text-xs text-gray-500">Stock Research Platform</p>
            </div>
          </div>
        </div>

        {/* Navigation */}
        <nav className="flex-1 p-4 space-y-1">
          {navigation.map((item) => (
            <NavLink
              key={item.name}
              to={item.to}
              end={item.to === '/'}
              onClick={() => setMenuOpen(false)}
              className={({ isActive }) =>
                `flex items-center space-x-3 px-4 py-3 rounded-lg transition-colors ${
                  isActive || (aliases && item.to === '/settings')
                    ? 'bg-primary-50 text-primary-700'
                    : 'text-gray-700 hover:bg-gray-50'
                }`
              }
            >
              <item.icon className="w-5 h-5" />
              <span className="font-medium">{item.name}</span>
              {item.to === '/alerts' && unread > 0 && (
                <span className="ml-auto px-2 py-0.5 rounded-full bg-primary-600 text-white text-xs font-semibold">
                  {unread}
                  <span className="sr-only"> new</span>
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        {/* Footer */}
        <div className="p-4 border-t border-gray-200">
          <p className="text-xs text-gray-500 text-center">
            v{__APP_VERSION__} • Self-hosted
          </p>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="md:hidden flex items-center space-x-3 px-4 py-3 bg-white border-b border-gray-200">
          <button
            onClick={() => setMenuOpen((open) => !open)}
            aria-label={menuOpen ? 'Close menu' : unread > 0 ? `Open menu, ${unread} new alerts` : 'Open menu'}
            className="relative p-2 -ml-2 text-gray-700 hover:bg-gray-100 rounded-lg"
          >
            {menuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
            {!menuOpen && unread > 0 && <span className="absolute top-1.5 right-1.5 w-2.5 h-2.5 rounded-full bg-primary-600" />}
          </button>
          <span className="font-bold text-gray-900">Stonk Bro</span>
        </div>
        {/* keyed by path, so a new page starts at the top */}
        <div key={pathname} className="flex-1 overflow-auto">
          <Outlet />
        </div>
      </div>
    </div>
  )
}
