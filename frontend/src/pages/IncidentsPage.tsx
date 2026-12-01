import { useEffect, useState } from 'react'
import { incidentApi, orgApi, type AIAnalysis } from '@/lib/api'
import { CheckCircle, Brain, X, Clock, AlertTriangle, Shield } from 'lucide-react'
import toast from 'react-hot-toast'
import { AIAnalysisPanel } from '@/components/AIAnalysisPanel'

interface Incident {
  id: string
  service_id: string
  title: string
  description: string | null
  severity: string
  status: string
  fingerprint: string | null
  ai_analysis?: AIAnalysis | null
  detected_at: string
  acknowledged_at: string | null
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

const severityIcon: Record<string, React.ReactNode> = {
  critical: <Shield size={14} className="text-red-400" />,
  high: <AlertTriangle size={14} className="text-orange-400" />,
  medium: <AlertTriangle size={14} className="text-yellow-400" />,
  low: <AlertTriangle size={14} className="text-blue-400" />,
}

function IncidentTimeline({ incident }: { incident: Incident }) {
  const steps = [
    { label: 'Detected', time: incident.detected_at, done: true },
    { label: 'Acknowledged', time: incident.acknowledged_at, done: !!incident.acknowledged_at },
    { label: 'Resolved', time: incident.resolved_at, done: !!incident.resolved_at },
  ]
  return (
    <div className="flex items-start gap-0">
      {steps.map((step, i) => (
        <div key={i} className="flex-1 relative">
          <div className="flex flex-col items-center">
            <div
              className={`w-5 h-5 rounded-full flex items-center justify-center border-2 z-10 ${
                step.done
                  ? 'bg-brand-600 border-brand-500'
                  : 'bg-slate-800 border-slate-700'
              }`}
            >
              {step.done && <div className="w-2 h-2 rounded-full bg-white" />}
            </div>
            {i < steps.length - 1 && (
              <div className={`absolute top-2.5 left-1/2 w-full h-0.5 ${
                step.done ? 'bg-brand-600' : 'bg-slate-700'
              }`} />
            )}
          </div>
          <div className="mt-2 text-center">
            <p className={`text-xs font-medium ${step.done ? 'text-slate-300' : 'text-slate-600'}`}>
              {step.label}
            </p>
            {step.time && (
              <p className="text-xs text-slate-500 mt-0.5">
                {new Date(step.time).toLocaleTimeString()}
              </p>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}

function IncidentDetailDrawer({
  incident,
  onClose,
  onUpdate,
}: {
  incident: Incident
  onClose: () => void
  onUpdate: (updated: Incident) => void
}) {
  const [updating, setUpdating] = useState(false)
  const [localInc, setLocalInc] = useState(incident)

  const updateStatus = async (status: string) => {
    setUpdating(true)
    try {
      const { data } = await incidentApi.update(localInc.id, { status })
      setLocalInc(data as Incident)
      onUpdate(data as Incident)
      toast.success(`Incident ${status}`)
    } catch {
      toast.error('Update failed')
    } finally {
      setUpdating(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" onClick={onClose} />
      {/* Panel */}
      <div className="relative bg-slate-900 border-l border-slate-800 w-full max-w-2xl overflow-y-auto shadow-2xl">
        {/* Header */}
        <div className="sticky top-0 bg-slate-900 border-b border-slate-800 px-6 py-4 flex items-start justify-between gap-4 z-10">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap mb-1">
              {severityIcon[localInc.severity]}
              <span className={severityClass[localInc.severity] ?? 'badge badge-info'}>
                {localInc.severity}
              </span>
              <span className={statusClass[localInc.status] ?? 'badge badge-info'}>
                {localInc.status}
              </span>
            </div>
            <h2 className="text-base font-semibold text-white leading-tight">{localInc.title}</h2>
            {localInc.fingerprint && (
              <p className="text-xs text-slate-500 font-mono mt-1">fp: {localInc.fingerprint}</p>
            )}
          </div>
          <button onClick={onClose} className="p-1.5 hover:bg-slate-800 rounded-lg transition-colors">
            <X size={16} className="text-slate-400" />
          </button>
        </div>

        <div className="p-6 space-y-6">
          {/* Timeline */}
          <div>
            <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">
              Timeline
            </h3>
            <IncidentTimeline incident={localInc} />
          </div>

          {/* Description */}
          {localInc.description && (
            <div>
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">
                Description
              </h3>
              <p className="text-sm text-slate-300 leading-relaxed">{localInc.description}</p>
            </div>
          )}

          {/* Actions */}
          {['open', 'acknowledged', 'investigating'].includes(localInc.status) && (
            <div>
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">
                Actions
              </h3>
              <div className="flex flex-wrap gap-2">
                {localInc.status === 'open' && (
                  <button
                    onClick={() => updateStatus('acknowledged')}
                    disabled={updating}
                    className="btn-secondary text-xs"
                  >
                    Acknowledge
                  </button>
                )}
                {['open', 'acknowledged'].includes(localInc.status) && (
                  <button
                    onClick={() => updateStatus('investigating')}
                    disabled={updating}
                    className="btn-secondary text-xs"
                  >
                    Mark Investigating
                  </button>
                )}
                {localInc.status !== 'resolved' && (
                  <button
                    onClick={() => updateStatus('resolved')}
                    disabled={updating}
                    className="btn-primary text-xs"
                  >
                    Resolve
                  </button>
                )}
              </div>
            </div>
          )}

          {/* AI Analysis Panel */}
          <div>
            <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3 flex items-center gap-1.5">
              <Brain size={12} />
              AI Root-Cause Analysis
            </h3>
            <AIAnalysisPanel incidentId={localInc.id} initialAnalysis={localInc.ai_analysis ?? null} />
          </div>
        </div>
      </div>
    </div>
  )
}

export function IncidentsPage() {
  const [services, setServices] = useState<{ id: string; name: string }[]>([])
  const [selectedService, setSelectedService] = useState('')
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [loading, setLoading] = useState(false)
  const [statusFilter, setStatusFilter] = useState('')
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const init = async () => {
      try {
        const { data: orgs } = await orgApi.list()
        if (!active || !orgs.length) return
        const { data: svcs } = await orgApi.listServices(orgs[0].id)
        if (!active) return
        setServices(svcs)
        if (svcs.length > 0) setSelectedService(svcs[0].id)
      } catch {
        if (active) setError('Failed to load services')
      }
    }
    init()
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!selectedService) return
    let active = true
    const fetchIncidents = async () => {
      setLoading(true)
      setError(null)
      try {
        const { data } = await incidentApi.list(selectedService, { status: statusFilter || undefined })
        if (active) setIncidents(data as Incident[])
      } catch {
        if (active) setError('Failed to load incidents')
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchIncidents()
    return () => { active = false }
  }, [selectedService, statusFilter])

  const handleUpdate = (updated: Incident) => {
    setIncidents((prev) => prev.map((i) => (i.id === updated.id ? updated : i)))
    setSelectedIncident(updated)
  }

  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Incidents</h1>
        <p className="text-sm text-slate-400 mt-1">
          Track, acknowledge and resolve detected incidents · AI root-cause analysis available
        </p>
      </div>

      <div className="flex flex-wrap gap-3 mb-6">
        <select
          className="input w-48"
          value={selectedService}
          onChange={(e) => setSelectedService(e.target.value)}
        >
          {services.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <select
          className="input w-40"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All statuses</option>
          {['open', 'acknowledged', 'investigating', 'resolved', 'closed'].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="card border-red-800 bg-red-900/10 text-red-300 text-sm mb-4">{error}</div>
      )}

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
            <div
              key={inc.id}
              className="card hover:border-slate-600 transition-colors cursor-pointer"
              onClick={() => setSelectedIncident(inc)}
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-2 flex-wrap">
                    <span className={severityClass[inc.severity] ?? 'badge badge-info'}>
                      {inc.severity}
                    </span>
                    <span className={statusClass[inc.status] ?? 'badge badge-info'}>
                      {inc.status}
                    </span>
                    <span className="text-sm font-semibold text-white truncate">{inc.title}</span>
                  </div>
                  {inc.description && (
                    <p className="text-sm text-slate-400 mb-2 line-clamp-2">{inc.description}</p>
                  )}
                  <div className="flex items-center gap-3 text-xs text-slate-500">
                    <span className="flex items-center gap-1">
                      <Clock size={11} />
                      {new Date(inc.detected_at).toLocaleString()}
                    </span>
                    {inc.resolved_at && (
                      <span>· Resolved {new Date(inc.resolved_at).toLocaleString()}</span>
                    )}
                  </div>
                </div>
                <div className="shrink-0 flex items-center gap-2">
                  <span className="text-xs text-brand-400 flex items-center gap-1 opacity-60 hover:opacity-100 transition-opacity">
                    <Brain size={12} />
                    Analyze
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {selectedIncident && (
        <IncidentDetailDrawer
          key={selectedIncident.id}
          incident={selectedIncident}
          onClose={() => setSelectedIncident(null)}
          onUpdate={handleUpdate}
        />
      )}
    </div>
  )
}
