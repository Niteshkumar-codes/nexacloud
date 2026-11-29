export function MetricsPage() {
  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Metrics</h1>
        <p className="text-sm text-slate-400 mt-1">Application performance and infrastructure metrics</p>
      </div>
      <div className="card text-center py-16">
        <p className="text-slate-300 font-medium mb-2">Prometheus + Grafana Integration</p>
        <p className="text-slate-500 text-sm mb-4">
          Metrics are exported at <code className="font-mono text-brand-400">/metrics</code> in Prometheus format.
        </p>
        <a href="http://localhost:8000/metrics" target="_blank" rel="noreferrer"
          className="btn-secondary inline-flex items-center gap-2 text-sm">
          View raw metrics ↗
        </a>
      </div>
    </div>
  )
}

export function SettingsPage() {
  return (
    <div className="p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-white">Settings</h1>
        <p className="text-sm text-slate-400 mt-1">Account, organization and notification settings</p>
      </div>
      <div className="card">
        <p className="text-slate-400 text-sm">Settings panel coming in the next update.</p>
      </div>
    </div>
  )
}
