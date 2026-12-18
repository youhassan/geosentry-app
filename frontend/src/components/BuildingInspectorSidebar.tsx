import { useEffect, useState } from 'react'
import { Loader2, MessageSquare, X } from 'lucide-react'
import { fetchBuildingDetail, sendChatMessage } from '../lib/api'
import { HAZARD_META } from '../lib/constants'
import type {
  BuildingProperties,
  BuildingTimeseries,
  ChatResponse,
} from '../types/geosentry'
import { BuildingChart } from './BuildingChart'

interface BuildingInspectorSidebarProps {
  building: BuildingProperties
  onClose: () => void
  onOpenChatForBuilding?: (building: BuildingProperties) => void
}

function fmt(val: number | null | undefined, unit = '', digits = 2): string {
  if (val === null || val === undefined) return '—'
  return `${val.toFixed(digits)}${unit}`
}

export function BuildingInspectorSidebar({
  building,
  onClose,
  onOpenChatForBuilding,
}: BuildingInspectorSidebarProps) {
  const meta = HAZARD_META[building.hazard_level]

  const [timeseries, setTimeseries] = useState<BuildingTimeseries | null>(null)
  const [tsLoading, setTsLoading] = useState(true)
  const [tsError, setTsError] = useState<string | null>(null)

  const [aiResult, setAiResult] = useState<ChatResponse | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setTimeseries(null)
    setTsLoading(true)
    setTsError(null)
    setAiResult(null)
    setAiError(null)

    fetchBuildingDetail(building.building_id)
      .then((detail) => {
        if (!cancelled) {
          setTimeseries(detail.timeseries)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setTsError(
            err instanceof Error
              ? err.message
              : 'Failed to load building time-series.',
          )
        }
      })
      .finally(() => {
        if (!cancelled) setTsLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [building.building_id])

  const handleExplainWithAI = async () => {
    if (onOpenChatForBuilding) {
      onOpenChatForBuilding(building)
      return
    }
    try {
      setAiLoading(true)
      setAiError(null)
      const res = await sendChatMessage({
        message:
          'Explain why this building has its current hazard status, summarize its displacement trend, and state the recommended action.',
        building_id: building.building_id,
        cluster_id: building.cluster_id,
      })
      setAiResult(res)
    } catch (err) {
      setAiError(
        err instanceof Error ? err.message : 'Failed to fetch AI explanation.',
      )
    } finally {
      setAiLoading(false)
    }
  }

  return (
    <aside className="w-96 shrink-0 h-full border-l border-slate-200 bg-white flex flex-col overflow-hidden">
      {/* Docked Inspector Header */}
      <div className="px-4 py-3 border-b border-slate-200 flex items-start justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span
              className="h-2.5 w-2.5 rounded-full shrink-0"
              style={{ backgroundColor: meta.color }}
            />
            <h2 className="tabular-nums text-sm font-semibold text-slate-900">
              {building.building_id}
            </h2>
            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-[10px] font-medium text-slate-600">
              {building.geometry_type}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-500 truncate">
            {building.cluster_name} · Scatterer{' '}
            <span className="tabular-nums">{building.ps_ids ?? 'N/A'}</span>
          </p>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close building inspector"
          className="h-7 w-7 shrink-0 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center transition-colors cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Scrollable Inspector Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* Status & Engineering Action */}
        <div className="rounded-md bg-slate-50 p-3 space-y-2">
          <div className="flex items-center gap-2">
            <span
              className="h-2.5 w-2.5 rounded-full shrink-0"
              style={{ backgroundColor: meta.color }}
            />
            <span className="text-xs font-semibold text-slate-900">
              {building.hazard_label}
            </span>
          </div>
          {building.priority_tier && (
            <div className="text-[11px] text-slate-500 pl-4.5">
              Anomaly Priority: {building.priority_tier}
            </div>
          )}
          <div className="pt-2 border-t border-slate-200/70 text-xs leading-relaxed text-slate-700">
            <span className="font-medium text-slate-900">Action: </span>
            {building.recommended_action}
          </div>
        </div>

        {/* Interactive Displacement Time-Series Chart */}
        <div>
          {tsLoading ? (
            <div className="h-56 rounded-md border border-slate-200 bg-slate-50 flex items-center justify-center gap-2 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading radar displacement series...
            </div>
          ) : tsError ? (
            <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
              {tsError}
            </div>
          ) : timeseries ? (
            <BuildingChart building={building} timeseries={timeseries} />
          ) : null}
        </div>

        {/* Forecast Summary (when available) */}
        {building.has_forecast && (
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                12-Month Forecast
              </span>
              <span className="text-[11px] text-slate-500">
                {building.selected_model ?? 'Harmonic Piecewise Ridge'}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">6m Delta</div>
                <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                  {fmt(building.forecast_6m_delta_mm, ' mm', 2)}
                </div>
              </div>
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">12m Delta</div>
                <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                  {fmt(building.forecast_12m_delta_mm, ' mm', 2)}
                </div>
              </div>
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">Projected 12m Net</div>
                <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                  {fmt(building.projected_12m_net_mm, ' mm', 2)}
                </div>
              </div>
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">Late-2020 95% CI</div>
                <div className="mt-0.5 text-xs font-semibold text-slate-900">
                  {building.late_breach_95ci === null
                    ? '—'
                    : building.late_breach_95ci
                      ? 'Breached'
                      : 'Within Bounds'}
                </div>
              </div>
              {building.backtest_rmse_mm !== null && (
                <div className="rounded-md bg-slate-50 p-2.5">
                  <div className="text-[11px] text-slate-500">Backtest RMSE</div>
                  <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                    {fmt(building.backtest_rmse_mm, ' mm', 2)}
                  </div>
                </div>
              )}
              {building.detected_knot_yr !== null && (
                <div className="rounded-md bg-slate-50 p-2.5">
                  <div className="text-[11px] text-slate-500">Auto Knot</div>
                  <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                    {fmt(building.detected_knot_yr, ' yr', 2)}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Observed Kinematics & Radar Quality */}
        <div>
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            Kinematics & Radar Quality
          </span>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Net Displacement</div>
              <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                {fmt(building.net_disp_mm, ' mm', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Final Risk Score</div>
              <div className="mt-0.5 tabular-nums text-xs font-semibold text-slate-900">
                {fmt(building.final_risk_score, '', 3)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Trend Velocity</div>
              <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                {fmt(building.trend_vel_mm_yr, ' mm/yr', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Last 120d Velocity</div>
              <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                {fmt(building.vel_last_120d_mm_yr, ' mm/yr', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">120d Velocity Delta</div>
              <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                {fmt(building.vel_delta_120d_mm_yr, ' mm/yr', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Neighborhood Z</div>
              <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                {fmt(building.neighborhood_z_score, ' σ', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Mean Coherence</div>
              <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                {fmt(building.mean_coherence, '', 3)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Radar Link</div>
              <div className="mt-0.5 text-xs font-medium text-slate-900">
                {building.join_type === 'buffer'
                  ? 'Direct / Buffer'
                  : `Fallback (${fmt(building.min_dist_m, 'm', 0)})`}
              </div>
            </div>
            {building.seasonal_amp_mm !== null && (
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">Seasonal Amp.</div>
                <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                  {fmt(building.seasonal_amp_mm, ' mm', 2)}
                </div>
              </div>
            )}
            {building.changepoint_date && (
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">Changepoint</div>
                <div className="mt-0.5 tabular-nums text-xs font-medium text-slate-900">
                  {building.changepoint_date}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Explain with AI Action + Inline Preview */}
        <div className="space-y-2.5">
          <button
            type="button"
            onClick={handleExplainWithAI}
            disabled={aiLoading}
            className="h-9 w-full rounded-md bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-60 text-xs font-medium flex items-center justify-center gap-2 transition-colors cursor-pointer"
          >
            {aiLoading ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Generating explanation...
              </>
            ) : (
              <>
                <MessageSquare className="h-3.5 w-3.5" />
                Explain this building with AI
              </>
            )}
          </button>

          {aiError && (
            <div className="rounded-md bg-slate-50 p-3 text-xs text-slate-600">
              {aiError}
            </div>
          )}

          {aiResult && (
            <div className="rounded-md border border-slate-200 bg-slate-50 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  AI Engineering Summary
                </span>
                <span className="text-[10px] text-slate-500">
                  {aiResult.mode === 'rag' ? 'RAG' : 'Structured Context'}
                </span>
              </div>
              <div className="text-xs leading-relaxed text-slate-800 whitespace-pre-line">
                {aiResult.answer.replace(/\*\*/g, '').replace(/`/g, '')}
              </div>
            </div>
          )}
        </div>

        {/* Geometry & Location Footer */}
        <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500 tabular-nums">
          <span>
            {building.centroid_lat.toFixed(5)}, {building.centroid_lon.toFixed(5)}
          </span>
          <span>
            {building.area_m2 !== null ? `${building.area_m2.toFixed(0)} m²` : ''}
            {building.perimeter_m !== null
              ? ` · ${building.perimeter_m.toFixed(0)} m`
              : ''}
          </span>
        </div>
      </div>
    </aside>
  )
}
