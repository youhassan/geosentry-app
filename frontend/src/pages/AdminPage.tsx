import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  CheckCircle2,
  Database,
  FileText,
  Lock,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Bot,
  Upload,
  AlertCircle,
} from 'lucide-react'
import {
  adminLogin,
  fetchAdminStatus,
  refreshAdminRag,
  syncLocalToSupabase,
  uploadAdminDataset,
  uploadAdminKnowledge,
} from '../lib/api'
import type { AdminStatusResponse, AdminUploadResponse } from '../types/geosentry'

const SESSION_KEY = 'geosentry_admin_password'

interface AdminPageProps {
  onNavigateHome: () => void
}

interface UploadBucketProps {
  id: string
  label: string
  hint: string
  accept: string
  multiple?: boolean
  files: File[]
  onChange: (files: File[]) => void
}

function UploadBucket({
  id,
  label,
  hint,
  accept,
  multiple = false,
  files,
  onChange,
}: UploadBucketProps) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
      <div className="flex items-start justify-between gap-2 mb-1.5">
        <div>
          <label
            htmlFor={id}
            className="block text-xs font-semibold text-slate-800"
          >
            {label}
          </label>
          <p className="text-[11px] text-slate-500">{hint}</p>
        </div>
        {files.length > 0 && (
          <button
            type="button"
            onClick={() => onChange([])}
            className="text-[11px] font-medium text-slate-500 hover:text-slate-900 cursor-pointer"
          >
            Clear
          </button>
        )}
      </div>

      <input
        id={id}
        type="file"
        accept={accept}
        multiple={multiple}
        onChange={(e) => onChange(Array.from(e.target.files ?? []))}
        className="block w-full text-xs text-slate-600 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-slate-800 hover:file:bg-slate-100 cursor-pointer"
      />

      {files.length > 0 && (
        <ul className="mt-2 space-y-1">
          {files.map((f) => (
            <li
              key={`${f.name}-${f.size}`}
              className="flex items-center justify-between text-[11px] text-slate-700 bg-white border border-slate-200 rounded px-2 py-1"
            >
              <span className="truncate font-mono">{f.name}</span>
              <span className="text-slate-400 shrink-0 ml-2">
                {(f.size / 1024).toFixed(1)} KB
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function AdminPage({ onNavigateHome }: AdminPageProps) {
  const [password, setPassword] = useState<string>(
    () => sessionStorage.getItem(SESSION_KEY) ?? '',
  )
  const [passwordInput, setPasswordInput] = useState('')
  const [authenticated, setAuthenticated] = useState(false)
  const [authLoading, setAuthLoading] = useState(false)
  const [authError, setAuthError] = useState<string | null>(null)

  const [status, setStatus] = useState<AdminStatusResponse | null>(null)
  const [statusLoading, setStatusLoading] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  // Upload form state
  const [rankedCsv, setRankedCsv] = useState<File[]>([])
  const [featureCsvs, setFeatureCsvs] = useState<File[]>([])
  const [timeseriesCsvs, setTimeseriesCsvs] = useState<File[]>([])
  const [forecastReportCsvs, setForecastReportCsvs] = useState<File[]>([])
  const [forecastCurveCsvs, setForecastCurveCsvs] = useState<File[]>([])
  const [polygonFiles, setPolygonFiles] = useState<File[]>([])
  const [uploadedBy, setUploadedBy] = useState('geosentry-team')
  const [notes, setNotes] = useState('')
  const [syncSupabase, setSyncSupabase] = useState(true)
  const [refreshRag, setRefreshRag] = useState(true)
  const [publishing, setPublishing] = useState(false)
  const [publishResult, setPublishResult] = useState<AdminUploadResponse | null>(
    null,
  )

  const [knowledgeFile, setKnowledgeFile] = useState<File | null>(null)
  const [ragBusy, setRagBusy] = useState(false)
  const [syncBusy, setSyncBusy] = useState(false)

  const loadStatus = useCallback(async (pwd: string) => {
    setStatusLoading(true)
    setActionError(null)
    try {
      const data = await fetchAdminStatus(pwd)
      setStatus(data)
      setAuthenticated(true)
      setSyncSupabase(data.supabase_configured)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to verify session'
      if (msg.includes('401')) {
        sessionStorage.removeItem(SESSION_KEY)
        setAuthenticated(false)
        setPassword('')
      } else {
        setActionError(msg)
      }
    } finally {
      setStatusLoading(false)
    }
  }, [])

  useEffect(() => {
    if (password) {
      void loadStatus(password)
    }
  }, [password, loadStatus])

  async function handleLogin(e: FormEvent) {
    e.preventDefault()
    if (!passwordInput.trim()) return
    setAuthLoading(true)
    setAuthError(null)
    try {
      await adminLogin(passwordInput)
      sessionStorage.setItem(SESSION_KEY, passwordInput)
      setPassword(passwordInput)
      setPasswordInput('')
      await loadStatus(passwordInput)
    } catch (err) {
      setAuthError(
        err instanceof Error && err.message.includes('401')
          ? 'Incorrect admin password.'
          : err instanceof Error
            ? err.message
            : 'Authentication failed.',
      )
    } finally {
      setAuthLoading(false)
    }
  }

  function handleSignOut() {
    sessionStorage.removeItem(SESSION_KEY)
    setPassword('')
    setAuthenticated(false)
    setStatus(null)
    setPublishResult(null)
    setActionError(null)
    setActionMessage(null)
  }

  const totalSelectedFiles =
    rankedCsv.length +
    featureCsvs.length +
    timeseriesCsvs.length +
    forecastReportCsvs.length +
    forecastCurveCsvs.length +
    polygonFiles.length

  async function handlePublish(e: FormEvent) {
    e.preventDefault()
    if (totalSelectedFiles === 0) {
      setActionError('Attach at least one CSV or polygon file before publishing.')
      return
    }
    setPublishing(true)
    setActionError(null)
    setActionMessage(null)
    setPublishResult(null)

    try {
      const form = new FormData()
      if (rankedCsv[0]) form.append('ranked_csv', rankedCsv[0])
      for (const f of featureCsvs) form.append('feature_csvs', f)
      for (const f of timeseriesCsvs) form.append('timeseries_csvs', f)
      for (const f of forecastReportCsvs) form.append('forecast_report_csvs', f)
      for (const f of forecastCurveCsvs) form.append('forecast_curve_csvs', f)
      for (const f of polygonFiles) form.append('polygon_files', f)

      form.set('uploaded_by', uploadedBy.trim() || 'admin')
      form.set('notes', notes.trim())
      form.set('sync_supabase', String(syncSupabase))
      form.set('refresh_rag', String(refreshRag))

      const res = await uploadAdminDataset(password, form)
      setPublishResult(res)
      setRankedCsv([])
      setFeatureCsvs([])
      setTimeseriesCsvs([])
      setForecastReportCsvs([])
      setForecastCurveCsvs([])
      setPolygonFiles([])
      setNotes('')
      await loadStatus(password)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setPublishing(false)
    }
  }

  async function handleRefreshRag() {
    setRagBusy(true)
    setActionError(null)
    setActionMessage(null)
    try {
      const res = await refreshAdminRag(password)
      setActionMessage(
        `Radar Sweep RAG index rebuilt (${res.rag_status.knowledge_chunks} chunks).`,
      )
      await loadStatus(password)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'RAG refresh failed.')
    } finally {
      setRagBusy(false)
    }
  }

  async function handleUploadKnowledge(e: FormEvent) {
    e.preventDefault()
    if (!knowledgeFile) return
    setRagBusy(true)
    setActionError(null)
    setActionMessage(null)
    try {
      const res = await uploadAdminKnowledge(password, knowledgeFile)
      setKnowledgeFile(null)
      setActionMessage(
        `Knowledge file uploaded and BM25 index rebuilt (${res.rag_status.knowledge_chunks} chunks).`,
      )
      await loadStatus(password)
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : 'Knowledge upload failed.',
      )
    } finally {
      setRagBusy(false)
    }
  }

  async function handleManualSupabaseSync() {
    setSyncBusy(true)
    setActionError(null)
    setActionMessage(null)
    try {
      const res = await syncLocalToSupabase(password, {
        reprocess: true,
        uploaded_by: uploadedBy.trim() || 'admin',
        notes: 'Manual reprocess & Supabase sync from /admin',
        refresh_rag: true,
      })
      setPublishResult(res)
      setActionMessage(
        `Synced ${res.clusters_processed} clusters and ${res.buildings_processed} buildings to Supabase.`,
      )
      await loadStatus(password)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Supabase sync failed.')
    } finally {
      setSyncBusy(false)
    }
  }

  if (!authenticated) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center p-4">
        <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2.5 mb-4">
            <div className="h-9 w-9 rounded-lg bg-slate-900 text-white flex items-center justify-center">
              <Lock className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold text-slate-900">
                GeoSentry Admin
              </h1>
              <p className="text-xs text-slate-500">
                Dataset publishing & RAG management
              </p>
            </div>
          </div>

          <form onSubmit={handleLogin} className="space-y-3">
            <div>
              <label
                htmlFor="admin-password"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Admin Password
              </label>
              <input
                id="admin-password"
                type="password"
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                placeholder="Enter ADMIN_PASSWORD"
                autoFocus
                className="h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm text-slate-900 focus:border-slate-900 focus:outline-none"
              />
            </div>

            {authError && (
              <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                <span>{authError}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={authLoading || !passwordInput.trim()}
              className="h-9 w-full rounded-md bg-slate-900 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
            >
              {authLoading ? 'Verifying...' : 'Unlock Admin Panel'}
            </button>
          </form>

          <button
            type="button"
            onClick={onNavigateHome}
            className="mt-4 w-full flex items-center justify-center gap-1.5 text-xs text-slate-500 hover:text-slate-900 cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Hazard Map
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white px-4 sm:px-6 h-14 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onNavigateHome}
            className="h-8 px-2.5 rounded-md border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-100 flex items-center gap-1.5 cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Map
          </button>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-slate-900" />
            <h1 className="text-sm font-semibold text-slate-900">
              GeoSentry Admin Panel
            </h1>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadStatus(password)}
            disabled={statusLoading}
            className="h-8 px-2.5 rounded-md border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-100 flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${statusLoading ? 'animate-spin' : ''}`}
            />
            Refresh
          </button>
          <button
            type="button"
            onClick={handleSignOut}
            className="h-8 px-2.5 rounded-md bg-slate-100 text-xs font-medium text-slate-700 hover:bg-slate-200 flex items-center gap-1.5 cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto p-4 sm:p-6 space-y-6">
        {/* Global Alerts */}
        {actionError && (
          <div className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 p-3.5 text-xs text-red-800">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{actionError}</span>
          </div>
        )}

        {actionMessage && (
          <div className="flex items-start gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-800">
            <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{actionMessage}</span>
          </div>
        )}

        {publishResult && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900 space-y-1.5">
            <div className="flex items-center gap-2 font-semibold">
              <CheckCircle2 className="h-4 w-4 text-emerald-700" />
              Dataset Published Successfully
            </div>
            <p>
              Processed <strong>{publishResult.clusters_processed}</strong>{' '}
              clusters and <strong>{publishResult.buildings_processed}</strong>{' '}
              buildings.
              {publishResult.supabase_synced && publishResult.supabase_summary
                ? ` Synced to Supabase (${publishResult.supabase_summary.buildings_upserted} buildings, ${publishResult.supabase_summary.timeseries_upserted} time-series).`
                : ' Supabase sync skipped.'}
              {publishResult.rag_refreshed
                ? ` RAG index refreshed (${publishResult.knowledge_chunks} chunks).`
                : ''}
            </p>
            {publishResult.saved_files.length > 0 && (
              <p className="text-[11px] text-emerald-700 font-mono">
                Saved: {publishResult.saved_files.join(', ')}
              </p>
            )}
          </div>
        )}

        {/* Status Cards */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-slate-500">
                Active API Dataset
              </span>
              <Database className="h-4 w-4 text-slate-400" />
            </div>
            <div className="text-xl font-semibold text-slate-900">
              {status ? `${status.building_count} buildings` : '—'}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              {status
                ? `${status.cluster_count} clusters · Source: ${status.data_source}`
                : 'Loading...'}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-slate-500">
                Supabase Postgres
              </span>
              <span
                className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                  status?.supabase_configured && !status.supabase_error
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'bg-amber-50 text-amber-700'
                }`}
              >
                {status?.supabase_configured
                  ? status.supabase_error
                    ? 'Error'
                    : 'Connected'
                  : 'Not Configured'}
              </span>
            </div>
            <div className="text-sm font-medium text-slate-900">
              {status?.supabase_counts
                ? `${status.supabase_counts.clusters ?? 0} clusters · ${status.supabase_counts.buildings ?? 0} buildings · ${status.supabase_counts.building_timeseries ?? 0} TS`
                : status?.supabase_error ?? 'Set SUPABASE_URL & key in .env'}
            </div>
            <button
              type="button"
              onClick={handleManualSupabaseSync}
              disabled={syncBusy || !status?.supabase_configured}
              className="mt-3 h-7 px-2.5 rounded-md border border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50 cursor-pointer"
            >
              {syncBusy ? 'Syncing...' : 'Reprocess & Sync Local → Supabase'}
            </button>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-slate-500">
                Radar Sweep RAG
              </span>
              <Bot className="h-4 w-4 text-slate-400" />
            </div>
            <div className="text-xl font-semibold text-slate-900">
              {status ? `${status.rag_status.knowledge_chunks} chunks` : '—'}
            </div>
            <div className="mt-1 flex items-center justify-between gap-2">
              <span className="text-xs text-slate-500">
                {status?.rag_status.has_server_api_key
                  ? `Gemini (${status.rag_status.default_model})`
                  : 'Offline fallback mode'}
              </span>
              <button
                type="button"
                onClick={handleRefreshRag}
                disabled={ragBusy}
                className="h-7 px-2.5 rounded-md border border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50 cursor-pointer"
              >
                {ragBusy ? 'Refreshing...' : 'Refresh RAG'}
              </button>
            </div>
          </div>
        </section>

        {/* Main Grid: Upload Form + Knowledge Management */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Upload & Publish Form */}
          <form
            onSubmit={handlePublish}
            className="lg:col-span-2 rounded-xl border border-slate-200 bg-white p-5 space-y-4"
          >
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <Upload className="h-4 w-4 text-slate-700" />
                  Publish Cluster Data & Polygons
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Upload any combination of raw CSVs or building footprints. GeoSentry
                  will standardize, sync to Supabase, and refresh the live map & RAG.
                </p>
              </div>
              <span className="text-xs font-medium text-slate-500">
                {totalSelectedFiles} file(s) staged
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <UploadBucket
                id="ranked-csv"
                label="Master Ranked Buildings CSV"
                hint="all_clusters_final_ranked_buildings.csv"
                accept=".csv"
                files={rankedCsv}
                onChange={setRankedCsv}
              />
              <UploadBucket
                id="polygon-files"
                label="Building Polygons (.geojson / .gpkg)"
                hint="Upgrades centroid Points to real Polygon footprints"
                accept=".geojson,.gpkg"
                multiple
                files={polygonFiles}
                onChange={setPolygonFiles}
              />
              <UploadBucket
                id="feature-csvs"
                label="Cluster Feature CSVs"
                hint="building_features_<cluster>.csv"
                accept=".csv"
                multiple
                files={featureCsvs}
                onChange={setFeatureCsvs}
              />
              <UploadBucket
                id="timeseries-csvs"
                label="Cluster Time-Series CSVs"
                hint="building_timeseries_<cluster>.csv"
                accept=".csv"
                multiple
                files={timeseriesCsvs}
                onChange={setTimeseriesCsvs}
              />
              <UploadBucket
                id="forecast-report-csvs"
                label="Forecast Master Reports"
                hint="*_master_report.csv"
                accept=".csv"
                multiple
                files={forecastReportCsvs}
                onChange={setForecastReportCsvs}
              />
              <UploadBucket
                id="forecast-curve-csvs"
                label="Forecast Curve CSVs"
                hint="*_forecast_curves.csv"
                accept=".csv"
                multiple
                files={forecastCurveCsvs}
                onChange={setForecastCurveCsvs}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <div>
                <label
                  htmlFor="uploaded-by"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Uploaded By
                </label>
                <input
                  id="uploaded-by"
                  type="text"
                  value={uploadedBy}
                  onChange={(e) => setUploadedBy(e.target.value)}
                  placeholder="e.g. youssef"
                  className="h-8 w-full rounded-md border border-slate-300 px-2.5 text-xs text-slate-900 focus:border-slate-900 focus:outline-none"
                />
              </div>
              <div>
                <label
                  htmlFor="upload-notes"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Release Notes (Optional)
                </label>
                <input
                  id="upload-notes"
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g. Added Cluster 15 footprints"
                  className="h-8 w-full rounded-md border border-slate-300 px-2.5 text-xs text-slate-900 focus:border-slate-900 focus:outline-none"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-slate-100">
              <div className="flex flex-wrap items-center gap-4 text-xs text-slate-700">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={syncSupabase}
                    disabled={!status?.supabase_configured}
                    onChange={(e) => setSyncSupabase(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Sync to Supabase
                </label>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={refreshRag}
                    onChange={(e) => setRefreshRag(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Refresh RAG Index
                </label>
              </div>

              <button
                type="submit"
                disabled={publishing || totalSelectedFiles === 0}
                className="h-9 px-4 rounded-md bg-slate-900 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50 flex items-center gap-2 cursor-pointer"
              >
                <Upload className="h-3.5 w-3.5" />
                {publishing ? 'Publishing...' : 'Publish Dataset'}
              </button>
            </div>
          </form>

          {/* RAG Knowledge Files */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
            <div className="border-b border-slate-100 pb-3">
              <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                <FileText className="h-4 w-4 text-slate-700" />
                RAG Knowledge Docs
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Markdown docs indexed by Radar Sweep BM25 search.
              </p>
            </div>

            <form onSubmit={handleUploadKnowledge} className="space-y-2.5">
              <input
                type="file"
                accept=".md"
                onChange={(e) => setKnowledgeFile(e.target.files?.[0] ?? null)}
                className="block w-full text-xs text-slate-600 file:mr-2.5 file:rounded-md file:border file:border-slate-300 file:bg-slate-50 file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-slate-800 hover:file:bg-slate-100 cursor-pointer"
              />
              <button
                type="submit"
                disabled={!knowledgeFile || ragBusy}
                className="h-8 w-full rounded-md border border-slate-300 bg-white text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
              >
                {ragBusy ? 'Indexing...' : 'Upload .md & Rebuild Index'}
              </button>
            </form>

            <div className="space-y-1.5 max-h-64 overflow-y-auto">
              {(status?.knowledge_files ?? []).map((kf) => (
                <div
                  key={kf.name}
                  className="flex items-center justify-between rounded-md border border-slate-100 bg-slate-50 px-2.5 py-1.5 text-xs"
                >
                  <span className="font-mono text-slate-700 truncate">
                    {kf.name}
                  </span>
                  <span className="text-[11px] text-slate-400 shrink-0 ml-2">
                    {(kf.size_bytes / 1024).toFixed(1)} KB
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Recent Uploads Audit Log */}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-semibold text-slate-900 mb-3">
            Recent Supabase Upload Log
          </h2>
          {status?.recent_uploads && status.recent_uploads.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-4 font-medium">Timestamp</th>
                    <th className="py-2 pr-4 font-medium">Cluster</th>
                    <th className="py-2 pr-4 font-medium">Uploaded By</th>
                    <th className="py-2 pr-4 font-medium">Buildings</th>
                    <th className="py-2 font-medium">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {status.recent_uploads.map((row, idx) => (
                    <tr key={row.id ?? idx} className="text-slate-700">
                      <td className="py-2 pr-4 whitespace-nowrap font-mono text-[11px] text-slate-500">
                        {row.created_at
                          ? new Date(row.created_at).toLocaleString()
                          : '—'}
                      </td>
                      <td className="py-2 pr-4 font-mono">
                        {row.cluster_id ?? 'all'}
                      </td>
                      <td className="py-2 pr-4">{row.uploaded_by}</td>
                      <td className="py-2 pr-4">{row.buildings_upserted}</td>
                      <td className="py-2 text-slate-600">{row.notes ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              {status?.supabase_configured
                ? 'No upload log entries found yet.'
                : 'Connect Supabase to view persistent upload audit logs.'}
            </p>
          )}
        </section>
      </main>
    </div>
  )
}
