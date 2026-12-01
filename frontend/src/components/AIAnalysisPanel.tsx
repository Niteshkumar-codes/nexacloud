import { useState } from 'react'
import { incidentApi, type AIAnalysis } from '@/lib/api'
import {
  Brain,
  ChevronDown,
  ChevronRight,
  AlertCircle,
  CheckCircle2,
  Loader2,
  Info,
  Lightbulb,
  Search,
  ShieldAlert,
} from 'lucide-react'

const confidenceBadge: Record<string, string> = {
  high: 'bg-emerald-900/30 text-emerald-300 border border-emerald-800',
  medium: 'bg-yellow-900/30 text-yellow-300 border border-yellow-800',
  low: 'bg-slate-800 text-slate-400 border border-slate-700',
}

function Section({
  icon: Icon,
  title,
  children,
  defaultOpen = true,
}: {
  icon: React.ComponentType<{ size?: number; className?: string }>
  title: string
  children: React.ReactNode
  defaultOpen?: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="border border-slate-700/50 rounded-lg overflow-hidden">
      <button
        className="w-full flex items-center gap-2 px-4 py-3 bg-slate-800/60 hover:bg-slate-800 transition-colors text-left"
        onClick={() => setOpen(!open)}
      >
        <Icon size={15} className="text-brand-400 shrink-0" />
        <span className="text-sm font-semibold text-slate-200 flex-1">{title}</span>
        {open ? (
          <ChevronDown size={14} className="text-slate-500" />
        ) : (
          <ChevronRight size={14} className="text-slate-500" />
        )}
      </button>
      {open && <div className="px-4 py-3 bg-slate-900/40">{children}</div>}
    </div>
  )
}

function EvidenceList({ items }: { items: string[] }) {
  if (!items.length) return <p className="text-slate-500 text-xs italic">No evidence references.</p>
  return (
    <ul className="space-y-1">
      {items.map((ev, i) => (
        <li key={i} className="flex items-start gap-2 text-xs text-slate-300 font-mono bg-slate-800/50 rounded px-2 py-1">
          <span className="text-slate-500 shrink-0 mt-0.5">›</span>
          <span className="break-all">{ev}</span>
        </li>
      ))}
    </ul>
  )
}

export function AIAnalysisPanel({
  incidentId,
  initialAnalysis = null,
}: {
  incidentId: string
  initialAnalysis?: AIAnalysis | null
}) {
  const [analysis, setAnalysis] = useState<AIAnalysis | null>(initialAnalysis)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = async () => {
    setLoading(true)
    setError(null)
    try {
      const { data } = await incidentApi.analyze(incidentId)
      setAnalysis(data)
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'AI analysis failed. Please try again.'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  if (!analysis && !loading) {
    return (
      <div className="card border-dashed border-slate-700">
        <div className="flex items-center gap-3 mb-3">
          <Brain size={20} className="text-brand-400" />
          <h3 className="text-sm font-semibold text-white">AI Root-Cause Analysis</h3>
        </div>
        <p className="text-xs text-slate-400 mb-4">
          Run Gemini-powered analysis to identify probable root causes, supporting evidence,
          and remediation steps from log data.
        </p>
        {error && (
          <div className="flex items-start gap-2 bg-red-900/20 border border-red-800 rounded-lg px-3 py-2 mb-3">
            <AlertCircle size={14} className="text-red-400 shrink-0 mt-0.5" />
            <p className="text-xs text-red-300">{error}</p>
          </div>
        )}
        <button onClick={run} className="btn-primary text-xs flex items-center gap-2">
          <Brain size={13} />
          Analyze with AI
        </button>
      </div>
    )
  }

  if (loading) {
    return (
      <div className="card flex items-center gap-3">
        <Loader2 size={18} className="text-brand-400 animate-spin shrink-0" />
        <div>
          <p className="text-sm text-white font-medium">Analyzing incident…</p>
          <p className="text-xs text-slate-400">Retrieving logs and querying Gemini</p>
        </div>
      </div>
    )
  }

  if (!analysis) return null

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="flex items-start justify-between gap-4 card">
        <div className="flex items-center gap-2">
          <Brain size={16} className="text-brand-400" />
          <span className="text-sm font-semibold text-white">AI Analysis</span>
          <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${confidenceBadge[analysis.confidence] ?? confidenceBadge.low}`}>
            {analysis.confidence} confidence
          </span>
        </div>
        <div className="text-right">
          <p className="text-xs text-slate-500">{analysis.model_used}</p>
          <p className="text-xs text-slate-600">{analysis.log_count_analyzed} logs analyzed</p>
        </div>
      </div>

      {/* Summary */}
      <Section icon={Info} title="Incident Summary">
        <p className="text-sm text-slate-300 leading-relaxed">{analysis.incident_summary}</p>
      </Section>

      {/* Root causes */}
      <Section icon={ShieldAlert} title={`Root Cause Hypotheses (${analysis.probable_root_causes.length})`}>
        {analysis.probable_root_causes.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No probable root causes identified.</p>
        ) : (
          <div className="space-y-3">
            {analysis.probable_root_causes.map((rc, i) => (
              <div key={i} className="bg-slate-800/60 rounded-lg p-3">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs text-slate-500">#{i + 1}</span>
                  <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${confidenceBadge[rc.confidence] ?? confidenceBadge.low}`}>
                    {rc.confidence}
                  </span>
                </div>
                <p className="text-sm text-slate-200 mb-2">{rc.hypothesis}</p>
                {rc.supporting_evidence.length > 0 && (
                  <>
                    <p className="text-xs text-slate-500 mb-1 font-medium">Supporting evidence:</p>
                    <EvidenceList items={rc.supporting_evidence} />
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* Evidence */}
      <Section icon={Search} title="Supporting Evidence" defaultOpen={false}>
        <EvidenceList items={analysis.supporting_evidence} />
      </Section>

      {/* Remediation */}
      <Section icon={CheckCircle2} title="Suggested Remediation">
        {analysis.suggested_remediation.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No remediation steps available.</p>
        ) : (
          <ol className="space-y-1.5">
            {analysis.suggested_remediation.map((step, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-slate-300">
                <span className="text-brand-400 font-mono text-xs shrink-0 mt-0.5">{i + 1}.</span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        )}
      </Section>

      {/* Investigation steps */}
      <Section icon={Lightbulb} title="Investigation Steps" defaultOpen={false}>
        {analysis.investigation_steps.length === 0 ? (
          <p className="text-xs text-slate-500 italic">No investigation steps available.</p>
        ) : (
          <ol className="space-y-1.5">
            {analysis.investigation_steps.map((step, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-slate-300">
                <span className="text-brand-400 font-mono text-xs shrink-0 mt-0.5">{i + 1}.</span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        )}
      </Section>

      {/* Limitations */}
      {analysis.limitations.length > 0 && (
        <Section icon={AlertCircle} title="Limitations" defaultOpen={false}>
          <ul className="space-y-1">
            {analysis.limitations.map((lim, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-slate-400">
                <span className="text-yellow-500 shrink-0">⚠</span>
                <span>{lim}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {/* Re-analyze button */}
      <div className="flex justify-end">
        <button
          onClick={run}
          disabled={loading}
          className="btn-secondary text-xs flex items-center gap-1.5"
        >
          <Brain size={12} />
          Re-analyze
        </button>
      </div>

      {/* Audit note */}
      <p className="text-xs text-slate-600 text-right">
        Analyzed at {new Date(analysis.analyzed_at).toLocaleString()} · Hypotheses only, not confirmed causes
      </p>
    </div>
  )
}
