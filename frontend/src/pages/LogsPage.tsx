import { useEffect, useState } from 'react'
import { logApi, orgApi } from '@/lib/api'
import { Search, Filter } from 'lucide-react'

interface Log {
  id: string
  service_id: string
  level: string
  message: string
  source: string | null
  trace_id: string | null
  logged_at: string
  ingested_at: string
}

const levelBadge: Record<string, string> = {
  debug:    'badge badge-info',
  info:     'badge bg-blue-900/40 text-blue-300 border border-blue-800',
  warning:  'badge badge-medium',
  error:    'badge badge-high',
  critical: 'badge badge-critical',
}

export function LogsPage() {
  const [services, setServices] = useState<{ id: string; name: string }[]>([])
  const [selectedService, setSelectedService] = useState<string>('')
  const [logs, setLogs] = useState<Log[]>([])
  const [level, setLevel] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let active = true
    const init = async () => {
      try {
        const { data: orgs } = await orgApi.list()
        if (!active || orgs.length === 0) return
        const { data: svcs } = await orgApi.listServices(orgs[0].id)
        if (!active) return
        setServices(svcs)
        if (svcs.length > 0) setSelectedService(svcs[0].id)
      } catch {
        // handled cleanly
      }
    }
    init()
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!selectedService) return
    let active = true
    const fetchLogs = async () => {
      setLoading(true)
      try {
        const { data } = await logApi.list(selectedService, { level: level || undefined, page, page_size: 50 })
        if (active) setLogs(data)
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchLogs()
    return () => { active = false }
  }, [selectedService, level, page])

  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Log Explorer</h1>
        <p className="text-sm text-slate-400 mt-1">Search and filter application logs in real-time</p>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3 mb-6">
        <div className="relative">
          <Filter size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <select
            className="input pl-8 pr-8 w-48 appearance-none"
            value={selectedService}
            onChange={(e) => { setSelectedService(e.target.value); setPage(1) }}
          >
            {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        <select
          className="input w-36"
          value={level}
          onChange={(e) => { setLevel(e.target.value); setPage(1) }}
        >
          <option value="">All levels</option>
          {['debug','info','warning','error','critical'].map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>
      </div>

      {/* Log table */}
      <div className="card p-0 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-slate-500 text-sm">Loading logs…</div>
        ) : logs.length === 0 ? (
          <div className="p-12 text-center">
            <Search size={32} className="mx-auto text-slate-600 mb-3" />
            <p className="text-slate-400 text-sm">No logs found</p>
            <p className="text-slate-500 text-xs mt-1">
              Ingest logs via POST /api/v1/logs/ingest with your service API key
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-surface-border text-left">
                  <th className="px-4 py-3 text-xs font-medium text-slate-400 uppercase tracking-wider">Time</th>
                  <th className="px-4 py-3 text-xs font-medium text-slate-400 uppercase tracking-wider">Level</th>
                  <th className="px-4 py-3 text-xs font-medium text-slate-400 uppercase tracking-wider">Message</th>
                  <th className="px-4 py-3 text-xs font-medium text-slate-400 uppercase tracking-wider">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-border">
                {logs.map((log) => (
                  <tr key={log.id} className="hover:bg-surface-border/20 transition-colors">
                    <td className="px-4 py-3 text-xs text-slate-500 font-mono whitespace-nowrap">
                      {new Date(log.logged_at).toLocaleTimeString()}
                    </td>
                    <td className="px-4 py-3">
                      <span className={levelBadge[log.level] ?? 'badge badge-info'}>{log.level}</span>
                    </td>
                    <td className="px-4 py-3 text-slate-200 max-w-xl truncate font-mono text-xs">
                      {log.message}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">{log.source ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination */}
      {logs.length === 50 && (
        <div className="flex justify-center gap-3 mt-4">
          <button
            onClick={() => setPage(Math.max(1, page - 1))}
            className="btn-secondary text-xs px-3 py-1.5"
            disabled={page === 1}
          >Previous</button>
          <span className="text-sm text-slate-400 py-1.5">Page {page}</span>
          <button onClick={() => setPage(page + 1)} className="btn-secondary text-xs px-3 py-1.5">
            Next
          </button>
        </div>
      )}
    </div>
  )
}
