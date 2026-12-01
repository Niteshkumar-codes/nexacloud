import { useCallback, useEffect, useState } from 'react'
import { orgApi } from '@/lib/api'
import { Plus, Copy, RefreshCw, Server, Building2 } from 'lucide-react'
import toast from 'react-hot-toast'

interface Service {
  id: string
  name: string
  slug: string
  description: string | null
  status: string
  api_key_prefix: string
  last_seen_at: string | null
  created_at: string
  api_key?: string
}

interface Org { id: string; name: string; slug: string }

function CreateOrgModal({ onClose, onCreated }: {
  onClose: () => void
  onCreated: (org: Org) => void
}) {
  const [form, setForm] = useState({ name: '', slug: '', description: '' })
  const [loading, setLoading] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const payload = {
        name: form.name,
        slug: form.slug,
        ...(form.description.trim() ? { description: form.description.trim() } : {}),
      }
      const { data } = await orgApi.create(payload)
      onCreated(data)
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ?? 'Failed to create organization'
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 px-4">
      <div className="card w-full max-w-md">
        <h2 className="text-lg font-semibold text-white mb-4">Create Organization</h2>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Organization name</label>
            <input className="input" placeholder="Acme Corp" value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Slug (lowercase, hyphens)</label>
            <input className="input font-mono" placeholder="acme-corp" value={form.slug}
              onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '-') })} required />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Description (optional)</label>
            <input className="input" placeholder="Production infrastructure" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="flex gap-3 pt-2">
            <button type="button" onClick={onClose} className="btn-secondary flex-1">Cancel</button>
            <button type="submit" className="btn-primary flex-1" disabled={loading}>
              {loading ? 'Creating…' : 'Create organization'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function CreateServiceModal({ orgId, onClose, onCreated }: {
  orgId: string
  onClose: () => void
  onCreated: (svc: Service) => void
}) {
  const [form, setForm] = useState({ name: '', slug: '', description: '' })
  const [loading, setLoading] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const { data } = await orgApi.createService(orgId, form)
      onCreated(data)
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ?? 'Failed to create service'
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 px-4">
      <div className="card w-full max-w-md">
        <h2 className="text-lg font-semibold text-white mb-4">Register Service</h2>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Service name</label>
            <input className="input" placeholder="API Gateway" value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Slug (lowercase, hyphens)</label>
            <input className="input font-mono" placeholder="api-gateway" value={form.slug}
              onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '-') })} required />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Description (optional)</label>
            <input className="input" placeholder="Main API gateway service" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="flex gap-3 pt-2">
            <button type="button" onClick={onClose} className="btn-secondary flex-1">Cancel</button>
            <button type="submit" className="btn-primary flex-1" disabled={loading}>
              {loading ? 'Creating…' : 'Create service'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function ApiKeyReveal({ service, orgId, onRotated }: {
  service: Service
  orgId: string
  onRotated: (svc: Service) => void
}) {
  const [rotating, setRotating] = useState(false)

  const rotate = async () => {
    if (!confirm('This will invalidate the current API key. Continue?')) return
    setRotating(true)
    try {
      const { data } = await orgApi.rotateKey(orgId, service.id)
      onRotated(data)
      toast.success('API key rotated — save the new key now')
    } catch {
      toast.error('Failed to rotate key')
    } finally {
      setRotating(false)
    }
  }

  return (
    <div className="flex items-center gap-2">
      <code className="text-xs font-mono text-slate-300 bg-surface px-2 py-1 rounded border border-surface-border">
        {service.api_key ?? `${service.api_key_prefix}…`}
      </code>
      {service.api_key && (
        <button onClick={() => { navigator.clipboard.writeText(service.api_key!); toast.success('Copied!') }}
          className="text-slate-400 hover:text-brand-400 transition-colors" title="Copy key">
          <Copy size={14} />
        </button>
      )}
      <button onClick={rotate} disabled={rotating}
        className="text-slate-400 hover:text-yellow-400 transition-colors" title="Rotate key">
        <RefreshCw size={14} className={rotating ? 'animate-spin' : ''} />
      </button>
    </div>
  )
}

export function ServicesPage() {
  const [orgs, setOrgs] = useState<Org[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [selectedOrg, setSelectedOrg] = useState<Org | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [showCreateOrg, setShowCreateOrg] = useState(false)
  const [loading, setLoading] = useState(true)

  const loadServices = useCallback(async (orgId: string) => {
    setLoading(true)
    try {
      const { data } = await orgApi.listServices(orgId)
      setServices(data)
    } catch {
      toast.error('Failed to load services')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    orgApi.list()
      .then(({ data }) => {
        setOrgs(data)
        if (data.length > 0) {
          setSelectedOrg(data[0])
          loadServices(data[0].id)
        } else {
          setLoading(false)
        }
      })
      .catch(() => {
        toast.error('Failed to load organizations')
        setLoading(false)
      })
  }, [loadServices])

  const statusDot: Record<string, string> = {
    healthy: 'bg-emerald-400', degraded: 'bg-yellow-400',
    down: 'bg-red-400', unknown: 'bg-slate-500',
  }

  return (
    <div className="p-4 sm:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-8">
        <div>
          <h1 className="text-2xl font-bold text-white">Services</h1>
          <p className="text-sm text-slate-400 mt-1">Manage monitored applications and API keys</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => setShowCreateOrg(true)} className="btn-secondary flex items-center gap-2 text-sm">
            <Building2 size={15} /> New Organization
          </button>
          {selectedOrg && (
            <button onClick={() => setShowCreate(true)} className="btn-primary flex items-center gap-2 text-sm">
              <Plus size={16} /> Register Service
            </button>
          )}
        </div>
      </div>

      {/* Org selector */}
      {orgs.length > 1 && (
        <div className="mb-6 flex flex-wrap gap-2">
          {orgs.map((org) => (
            <button key={org.id}
              onClick={() => { setSelectedOrg(org); loadServices(org.id) }}
              className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                selectedOrg?.id === org.id
                  ? 'bg-brand-600 text-white'
                  : 'bg-surface-card text-slate-400 border border-surface-border hover:text-slate-200'
              }`}>{org.name}</button>
          ))}
        </div>
      )}

      {loading ? (
        <div className="text-slate-500 text-sm">Loading…</div>
      ) : !selectedOrg ? (
        <div className="card text-center py-16">
          <Building2 size={40} className="mx-auto text-slate-600 mb-4" />
          <p className="text-slate-300 font-medium mb-1">No organization yet</p>
          <p className="text-slate-500 text-sm mb-4">Create an organization before registering monitored services.</p>
          <button onClick={() => setShowCreateOrg(true)} className="btn-primary inline-flex items-center gap-2">
            <Building2 size={16} /> Create Organization
          </button>
        </div>
      ) : services.length === 0 ? (
        <div className="card text-center py-16">
          <Server size={40} className="mx-auto text-slate-600 mb-4" />
          <p className="text-slate-300 font-medium mb-1">No services yet</p>
          <p className="text-slate-500 text-sm mb-4">Register your first service to start ingesting logs.</p>
          <button onClick={() => setShowCreate(true)} className="btn-primary inline-flex items-center gap-2">
            <Plus size={16} /> Register Service
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {services.map((svc) => (
            <div key={svc.id} className="card">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <div className={`w-2 h-2 rounded-full ${statusDot[svc.status] ?? 'bg-slate-500'}`} />
                    <h3 className="font-semibold text-white">{svc.name}</h3>
                    <code className="text-xs text-slate-500 font-mono">{svc.slug}</code>
                  </div>
                  {svc.description && <p className="text-sm text-slate-400 mb-2">{svc.description}</p>}
                  <div className="flex items-center gap-4 text-xs text-slate-500">
                    <span>ID: <code className="font-mono text-slate-400">{svc.id.slice(0, 8)}…</code></span>
                    <span>{svc.last_seen_at ? `Last seen ${new Date(svc.last_seen_at).toLocaleString()}` : 'No activity'}</span>
                  </div>
                </div>
                <div>
                  <p className="text-xs text-slate-500 mb-1">API Key</p>
                  {selectedOrg && (
                    <ApiKeyReveal service={svc} orgId={selectedOrg.id}
                      onRotated={(updated) => setServices(services.map((s) => s.id === updated.id ? updated : s))} />
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {showCreateOrg && (
        <CreateOrgModal
          onClose={() => setShowCreateOrg(false)}
          onCreated={(org) => {
            setOrgs((prev) => [...prev, org])
            setSelectedOrg(org)
            setServices([])
            setShowCreateOrg(false)
            toast.success(`Organization "${org.name}" created`)
          }}
        />
      )}

      {showCreate && selectedOrg && (
        <CreateServiceModal
          orgId={selectedOrg.id}
          onClose={() => setShowCreate(false)}
          onCreated={(svc) => { setServices([svc, ...services]); setShowCreate(false); toast.success(`Service "${svc.name}" created — save the API key!`) }}
        />
      )}
    </div>
  )
}
