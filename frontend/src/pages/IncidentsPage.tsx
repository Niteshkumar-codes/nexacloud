import { useEffect, useState } from 'react'
import { incidentApi, orgApi } from '@/lib/api'
import { CheckCircle } from 'lucide-react'
import toast from 'react-hot-toast'

interface Incident {
  id: string
  service_id: string
  title: string
  description: string | null
  severity: string
  status: string
  detected_at: string
  resolved_at: string | null
}

const severityClass: Record<string, string> = {
  critical: 'badge badge-critical',
  high:     'badge badge-high',
  medium:   'badge badge-medium',
  low:      'badge badge-low',
}

const statusClass: Record<string, string> = {
  open:          'badge bg-red-900/30 text-red-300 border border-red-800',
  acknowledged:  'badge bg-orange-900/30 text-orange-300 border border-orange-800',
  investigating: 'badge bg-purple-900/30 text-purple-300 border border-purple-800',
  resolved:      'badge bg-emerald-900/30 text-emerald-300 border border-emerald-800',
  closed:        'badge bg-slate-800 text-slate-400 border border-slate-700',
}

export function IncidentsPage() {
  const [services, setServices] = useState<{ id: string; name: string }[]>([])
  const [selectedService, setSelectedService] = useState('')
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [loading, setLoading] = useState(false)
  const [statusFilter, setStatusFilter] = useState('')

  useEffect(() => {
    orgApi.list().then(async ({ data: orgs }) => {
      if (!orgs.length) return
      const { data: svcs } = await orgApi.listServices(orgs[0].id)
      setServices(svcs)
      if (svcs.length > 0) setSelectedService(svcs[0].id)
    })
  }, [])

  useEffect(() => {
    if (!selectedService) return
    setLoading(true)
    incidentApi.list(selectedService, { status: statusFilter || undefined })
      .then(({ data }) => setIncidents(data))
      .finally(() => setLoading(false))
  }, [selectedService, statusFilter])

  const acknowledge = async (id: string) => {
    try {
      const { data } = await incidentApi.update(id, { status: 'acknowledged' })
      setIncidents(incidents.map((i) => i.id === id ? { ...i, status: data.status } : i))
      toast.success('Incident acknowledged')
    } catch { toast.error('Failed') }
  }

  const resolve = async (id: string) => {
    try {
      const { data } = await incidentApi.update(id, { status: 'resolved' })
      setIncidents(incidents.map((i) => i.id === id ? { ...i, status: data.status } : i))
      toast.success('Incident resolved')
    } catch { toast.error('Failed') }
  }

  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Incidents</h1>
        <p className="text-sm text-slate-400 mt-1">Track, acknowledge and resolve detected incidents</p>
      </div>

      <div className="flex flex-wrap gap-3 mb-6">
        <select
          className="input w-48"
          value={selectedService}
          onChange={(e) => setSelectedService(e.target.value)}
        >
          {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <select
          className="input w-40"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All statuses</option>
          {['open','acknowledged','investigating','resolved','closed'].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      {loading ? (
        <div className="text-slate-500 text-sm">Loading…</div>
      ) : incidents.length === 0 ? (
        <div className="card text-center py-16">
          <CheckCircle size={40} className="mx-auto text-emerald-600 mb-4" />
          <p className="text-slate-300 font-medium mb-1">No incidents</p>
          <p className="text-slate-500 text-sm">All systems are operating normally.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {incidents.map((inc) => (
            <div key={inc.id} className="card">
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-2 flex-wrap">
                    <span className={severityClass[inc.severity] ?? 'badge badge-info'}>{inc.severity}</span>
                    <span className={statusClass[inc.status] ?? 'badge badge-info'}>{inc.status}</span>
                    <span className="text-sm font-semibold text-white">{inc.title}</span>
                  </div>
                  {inc.description && <p className="text-sm text-slate-400 mb-2">{inc.description}</p>}
                  <p className="text-xs text-slate-500">
                    Detected {new Date(inc.detected_at).toLocaleString()}
                    {inc.resolved_at && ` · Resolved ${new Date(inc.resolved_at).toLocaleString()}`}
                  </p>
                </div>
                {inc.status === 'open' && (
                  <div className="flex gap-2 shrink-0">
                    <button onClick={() => acknowledge(inc.id)} className="btn-secondary text-xs px-3 py-1.5">
                      Acknowledge
                    </button>
                    <button onClick={() => resolve(inc.id)} className="btn-primary text-xs px-3 py-1.5">
                      Resolve
                    </button>
                  </div>
                )}
                {inc.status === 'acknowledged' && (
                  <button onClick={() => resolve(inc.id)} className="btn-primary text-xs px-3 py-1.5 shrink-0">
                    Resolve
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
