import { X } from 'lucide-react'
import { HAZARD_META } from '../lib/constants'
import type { BuildingProperties } from '../types/geosentry'

interface BuildingPreviewSidebarProps {
  building: BuildingProperties
  onClose: () => void
}

function fmt(val: number | null | undefined, unit = '', digits = 2): string {
  if (val === null || val === undefined) return '—'
  return `${val.toFixed(digits)}${unit}`
}

export function BuildingPreviewSidebar({
  building,
  onClose,
}: BuildingPreviewSidebarProps) {
  const meta = HAZARD_META[building.hazard_level]

  return (
    <aside className="w-84 shrink-0 h-full border-l border-slate-200 bg-white flex flex-col overflow-hidden">
      {/* Docked Panel Header */}
      <div className="px-4 py-3 border-b border-slate-200 flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span
              className="h-2.5 w-2.5 rounded-full shrink-0"
              style={{ backgroundColor: meta.color }}
            />
            <h2 className="tabular-nums text-sm font-semibold text-slate-900">
              {building.building_id}
            </h2>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            {building.cluster_name} · Scatterer{' '}
            <span className="tabular-nums">{building.ps_ids ?? 'N/A'}</span>
          </p>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close building panel"
          className="h-7 w-7 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-700 flex items-center justify-center transition-colors cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Scrollable Inspector Summary */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {/* Classification Summary */}
        <div>
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Status Classification
          </span>
          <div className="mt-1.5 rounded-md bg-slate-50 p-3">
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
              <div className="mt-1 text-xs text-slate-600 pl-4.5">
                Anomaly Tier: {building.priority_tier}
              </div>
            )}
          </div>
        </div>

        {/* Key Radar & Settlement Metrics */}
        <div>
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            Observed Kinematics
          </span>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Net Displacement</div>
              <div className="mt-0.5 tabular-nums text-sm font-semibold text-slate-900">
                {fmt(building.net_disp_mm, ' mm', 2)}
              </div>
            </div>
            <div className="rounded-md bg-slate-50 p-2.5">
              <div className="text-[11px] text-slate-500">Risk Score</div>
              <div className="mt-0.5 tabular-nums text-sm font-semibold text-slate-900">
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
          </div>
        </div>

        {/* Forecast Snapshot (when available) */}
        {building.has_forecast && (
          <div>
            <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
              12-Month Forecast ({building.selected_model ?? 'Ridge'})
            </span>
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">12m Forecast Delta</div>
                <div className="mt-0.5 tabular-nums text-sm font-semibold text-slate-900">
                  {fmt(building.forecast_12m_delta_mm, ' mm', 2)}
                </div>
              </div>
              <div className="rounded-md bg-slate-50 p-2.5">
                <div className="text-[11px] text-slate-500">Projected Net</div>
                <div className="mt-0.5 tabular-nums text-sm font-semibold text-slate-900">
                  {fmt(building.projected_12m_net_mm, ' mm', 2)}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Recommended Engineering Action */}
        <div>
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            Recommended Action
          </span>
          <p className="rounded-md bg-slate-50 p-3 text-xs leading-relaxed text-slate-800">
            {building.recommended_action}
          </p>
        </div>

        {/* Coordinates */}
        <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500 tabular-nums">
          <span>
            {building.centroid_lat.toFixed(5)}, {building.centroid_lon.toFixed(5)}
          </span>
          {building.area_m2 !== null && (
            <span>{building.area_m2.toFixed(0)} m²</span>
          )}
        </div>
      </div>
    </aside>
  )
}
