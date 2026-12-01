import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard, Server, FileText, AlertTriangle,
  BarChart2, Settings, LogOut, Zap, X
} from 'lucide-react'
import { useAuthStore } from '@/store/authStore'
import { authApi } from '@/lib/api'

const nav = [
  { to: '/dashboard',  label: 'Overview',  icon: LayoutDashboard },
  { to: '/services',   label: 'Services',  icon: Server },
  { to: '/logs',       label: 'Logs',      icon: FileText },
  { to: '/incidents',  label: 'Incidents', icon: AlertTriangle },
  { to: '/metrics',    label: 'Metrics',   icon: BarChart2 },
  { to: '/settings',   label: 'Settings',  icon: Settings },
]

export function Sidebar({
  mobileOpen = false,
  onClose,
}: {
  mobileOpen?: boolean
  onClose?: () => void
}) {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout, refreshToken } = useAuthStore()

  const handleLogout = async () => {
    if (refreshToken) {
      try { await authApi.logout(refreshToken) } catch {}
    }
    logout()
    onClose?.()
    navigate('/login')
  }

  const sidebarContent = (
    <aside className="w-60 min-h-screen bg-surface-card border-r border-surface-border flex flex-col">
      {/* Logo */}
      <div className="flex items-center justify-between px-6 py-5 border-b border-surface-border">
        <div className="flex items-center gap-2">
          <Zap className="text-brand-500" size={22} />
          <span className="font-bold text-lg tracking-tight text-white">NexaCloud</span>
        </div>
        {onClose && (
          <button
            onClick={onClose}
            aria-label="Close navigation menu"
            className="md:hidden p-1 rounded text-slate-400 hover:text-white"
          >
            <X size={18} />
          </button>
        )}
      </div>

      {/* Nav */}
      <nav className="flex-1 px-3 py-4 space-y-1">
        {nav.map(({ to, label, icon: Icon }) => {
          const active = location.pathname.startsWith(to)
          return (
            <Link
              key={to}
              to={to}
              onClick={onClose}
              className={`flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors
                ${active
                  ? 'bg-brand-600/20 text-brand-400 border border-brand-500/30'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-surface-border/50'
                }`}
            >
              <Icon size={16} />
              {label}
            </Link>
          )
        })}
      </nav>

      {/* User */}
      <div className="px-4 py-4 border-t border-surface-border">
        <div className="flex items-center gap-3 mb-3">
          <div className="w-8 h-8 rounded-full bg-brand-600 flex items-center justify-center text-white text-xs font-bold">
            {user?.full_name?.[0]?.toUpperCase() ?? 'U'}
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium text-slate-200 truncate">{user?.full_name}</p>
            <p className="text-xs text-slate-500 truncate">{user?.email}</p>
          </div>
        </div>
        <button
          onClick={handleLogout}
          className="flex items-center gap-2 text-slate-400 hover:text-red-400 text-xs transition-colors w-full"
        >
          <LogOut size={14} /> Sign out
        </button>
      </div>
    </aside>
  )

  return (
    <>
      <div className="hidden md:flex">{sidebarContent}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-black/60" onClick={onClose} />
          <div className="relative z-10 flex">{sidebarContent}</div>
        </div>
      )}
    </>
  )
}
