import { useEffect, useState } from 'react'
import { knowledgeApi } from '@/lib/api'
import { useAuthStore } from '@/store/authStore'

export function MetricsPage() {
  return (
    <div className="p-4 sm:p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Metrics</h1>
        <p className="text-sm text-slate-400 mt-1">Application performance and infrastructure metrics</p>
      </div>
      <div className="card text-center py-16">
        <p className="text-slate-300 font-medium mb-2">Prometheus + Grafana Integration</p>
        <p className="text-slate-500 text-sm mb-4">
          Metrics are exported at <code className="font-mono text-brand-400">/metrics</code> in Prometheus format.
        </p>
        <a href="/metrics" target="_blank" rel="noreferrer"
          className="btn-secondary inline-flex items-center gap-2 text-sm">
          View raw metrics ↗
        </a>
      </div>
    </div>
  )
}

export function SettingsPage() {
  const user = useAuthStore((s) => s.user)
  const [kbStatus, setKbStatus] = useState<{ backend: string; status: string } | null>(null)

  useEffect(() => {
    knowledgeApi.status()
      .then(({ data }) => setKbStatus(data))
      .catch(() => setKbStatus(null))
  }, [])

  return (
    <div className="p-4 sm:p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Settings</h1>
        <p className="text-sm text-slate-400 mt-1">Account and platform configuration</p>
      </div>

      <div className="card space-y-3">
        <h2 className="text-sm font-semibold text-white uppercase tracking-wider">Account</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <div>
            <p className="text-xs text-slate-500">Full Name</p>
            <p className="text-slate-200">{user?.full_name ?? '—'}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">Email</p>
            <p className="text-slate-200">{user?.email ?? '—'}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">System Role</p>
            <p className="text-slate-200 capitalize">{user?.system_role ?? '—'}</p>
          </div>
        </div>
      </div>

      <div className="card space-y-2">
        <h2 className="text-sm font-semibold text-white uppercase tracking-wider">RAG Knowledge Base</h2>
        <p className="text-sm text-slate-400">
          Active backend:{' '}
          <code className="font-mono text-brand-400">
            {kbStatus ? `${kbStatus.backend} (${kbStatus.status})` : 'unavailable'}
          </code>
        </p>
      </div>
    </div>
  )
}
