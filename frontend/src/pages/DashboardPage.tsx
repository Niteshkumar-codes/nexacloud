import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { orgApi } from '@/lib/api'
import { Server, Activity, AlertTriangle, FileText, TrendingUp } from 'lucide-react'

interface Service {
  id: string
  name: string
  slug: string
  status: string
  last_seen_at: string | null
  created_at: string
}

interface Org {
  id: string
  name: string
  slug: string
}

const statusColor: Record<string, string> = {
  healthy: 'status-healthy',
  degraded: 'status-degraded',
  down: 'status-down',
  unknown: 'status-unknown',
}

const statusDot: Record<string, string> = {
  healthy: 'bg-emerald-400',
  degraded: 'bg-yellow-400',
  down: 'bg-red-400',
  unknown: 'bg-slate-500',
}

function StatCard({ icon: Icon, label, value, sub }: {
  icon: React.ComponentType<{ size?: number; className?: string }>
  label: string
  value: number | string
  sub?: string
}) {
  return (
    <div className="card flex items-start gap-4">
      <div className="p-2 rounded-lg bg-brand-600/10 border border-brand-500/20">
        <Icon size={18} className="text-brand-400" />
      </div>
      <div>
        <p className="text-xs text-slate-400 font-medium">{label}</p>
        <p className="text-2xl font-bold text-white mt-0.5">{value}</p>
        {sub && <p className="text-xs text-slate-500 mt-0.5">{sub}</p>}
      </div>
    </div>
  )
}

export function DashboardPage() {
  const [orgs, setOrgs] = useState<Org[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const { data: orgList } = await orgApi.list()
        if (!active) return
        setOrgs(orgList)
        if (orgList.length > 0) {
          const { data: svcList } = await orgApi.listServices(orgList[0].id)
          if (active) setServices(svcList)
        }
      } catch {
        if (active) setError('Failed to load overview data')
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => { active = false }
  }, [])

  const healthy = services.filter((s) => s.status === 'healthy').length
  const down = services.filter((s) => s.status === 'down').length

  return (
    <div className="p-4 sm:p-8">
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-white">Overview</h1>
        <p className="text-sm text-slate-400 mt-1">
          {orgs.length > 0 ? orgs[0].name : 'No organization yet'}
        </p>
      </div>

      {error && (
        <div className="card border-red-800 bg-red-900/10 text-red-300 text-sm mb-6">{error}</div>
      )}

      {/* Stat cards */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-8">
        <StatCard icon={Server}        label="Total Services"   value={services.length} />
        <StatCard icon={Activity}      label="Healthy"          value={healthy} sub="services online" />
        <StatCard icon={AlertTriangle} label="Down"             value={down}    sub="need attention" />
        <StatCard icon={TrendingUp}    label="Organizations"    value={orgs.length} />
      </div>

      {/* Service health grid */}
      <div className="mb-6">
        <h2 className="text-sm font-semibold text-slate-300 mb-3 uppercase tracking-wider">
          Service Health
        </h2>
        {loading ? (
          <div className="text-slate-500 text-sm">Loading…</div>
        ) : services.length === 0 ? (
          <div className="card text-center py-10">
            <FileText size={32} className="mx-auto text-slate-600 mb-3" />
            <p className="text-slate-400 text-sm">No services registered yet.</p>
            <p className="text-slate-500 text-xs mt-1">
              Go to <Link to="/services" className="text-brand-400 hover:underline">Services</Link> to create an organization and register your first service.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {services.map((svc) => (
              <div key={svc.id} className="card hover:border-brand-500/40 transition-colors">
                <div className="flex items-start justify-between mb-3">
                  <div>
                    <p className="font-semibold text-white text-sm">{svc.name}</p>
                    <p className="text-xs text-slate-500 font-mono">{svc.slug}</p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <div className={`w-2 h-2 rounded-full ${statusDot[svc.status] ?? 'bg-slate-500'}`} />
                    <span className={`text-xs font-medium capitalize ${statusColor[svc.status] ?? ''}`}>
                      {svc.status}
                    </span>
                  </div>
                </div>
                <p className="text-xs text-slate-500">
                  {svc.last_seen_at
                    ? `Last seen ${new Date(svc.last_seen_at).toLocaleString()}`
                    : 'No activity yet'}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
