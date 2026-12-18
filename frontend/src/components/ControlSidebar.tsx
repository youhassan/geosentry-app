import { HAZARD_META, HAZARD_ORDER } from '../lib/constants'
import type {
  BuildingGeoJSONFeature,
  ClusterSummary,
  HazardCounts,
  HazardLevel,
} from '../types/geosentry'

interface ControlSidebarProps {
  clusters: ClusterSummary[]
  selectedClusterId: string | null
  onSelectCluster: (clusterId: string | null) => void
  selectedHazard: HazardLevel | null
  onSelectHazard: (level: HazardLevel | null) => void
  activeCounts: HazardCounts
  activeTotal: number
  visibleFeatures: BuildingGeoJSONFeature[]
  selectedBuildingId: string | null
  onSelectBuilding: (feature: BuildingGeoJSONFeature) => void
}

const SEVERITY_RANK: Record<HazardLevel, number> = {
  critical: 0,
  elevated: 1,
  watchlist: 2,
  normal: 3,
}

export function ControlSidebar({
  clusters,
  selectedClusterId,
  onSelectCluster,
  selectedHazard,
  onSelectHazard,
  activeCounts,
  activeTotal,
  visibleFeatures,
  selectedBuildingId,
  onSelectBuilding,
}: ControlSidebarProps) {
  const activeCluster = clusters.find((c) => c.cluster_id === selectedClusterId)

  const sortedPreview = [...visibleFeatures]
    .sort((a, b) => {
      const pa = a.properties
      const pb = b.properties
      const rankDiff =
        SEVERITY_RANK[pa.hazard_level] - SEVERITY_RANK[pb.hazard_level]
      if (rankDiff !== 0) return rankDiff
      return (pb.final_risk_score ?? 0) - (pa.final_risk_score ?? 0)
    })
    .slice(0, 25)

  return (
    <aside className="w-76 shrink-0 h-full border-r border-slate-200 bg-white flex flex-col overflow-hidden">
      {/* Scope Summary */}
      <div className="px-4 py-3 border-b border-slate-200">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Active Scope
          </span>
          <span className="text-[11px] tabular-nums text-slate-500">
            {activeCluster
              ? `${activeCluster.date_start ?? ''} → ${activeCluster.date_end ?? ''}`
              : '2015-05 → 2020-12'}
          </span>
        </div>
        <div className="mt-1.5 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold text-slate-900">
            {activeCluster ? activeCluster.name : 'All Kujukuri Clusters'}
          </h2>
          <span className="text-xs tabular-nums font-semibold text-slate-900">
            {visibleFeatures.length} / {activeTotal}
          </span>
        </div>
        <p className="mt-0.5 text-xs text-slate-500">
          {activeCluster
            ? activeCluster.has_forecast
              ? '12-month forecast + anomaly classification'
              : 'Multi-cluster anomaly priority ranking'
            : `${clusters.length} monitored coastal clusters in Chiba`}
        </p>
      </div>

      {/* Hazard Classification Filter */}
      <div className="px-4 py-3 border-b border-slate-200">
        <div className="flex items-center justify-between mb-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Hazard Classification
          </span>
          {selectedHazard && (
            <button
              type="button"
              onClick={() => onSelectHazard(null)}
              className="text-[11px] font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
            >
              Reset
            </button>
          )}
        </div>

        <div className="space-y-0.5">
          <button
            type="button"
            onClick={() => onSelectHazard(null)}
            className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs transition-colors cursor-pointer ${
              selectedHazard === null
                ? 'bg-slate-100 text-slate-950 font-semibold'
                : 'text-slate-700 hover:bg-slate-50'
            }`}
          >
            <span>All Hazard Levels</span>
            <span className="tabular-nums text-slate-600">{activeTotal}</span>
          </button>

          {HAZARD_ORDER.map((level) => {
            const meta = HAZARD_META[level]
            const count = activeCounts[level]
            const active = selectedHazard === level
            return (
              <button
                key={level}
                type="button"
                onClick={() => onSelectHazard(active ? null : level)}
                className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs transition-colors cursor-pointer ${
                  active
                    ? 'bg-slate-100 text-slate-950 font-semibold'
                    : 'text-slate-700 hover:bg-slate-50'
                }`}
              >
                <span className="flex items-center gap-2 min-w-0">
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: meta.color }}
                  />
                  <span className="truncate">{meta.shortLabel}</span>
                </span>
                <span className="tabular-nums text-slate-600">{count}</span>
              </button>
            )
          })}
        </div>
      </div>

      {/* Clusters Switcher */}
      <div className="px-4 py-3 border-b border-slate-200">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
          Clusters
        </span>
        <div className="space-y-0.5">
          {clusters.map((cluster) => {
            const active = selectedClusterId === cluster.cluster_id
            return (
              <button
                key={cluster.cluster_id}
                type="button"
                onClick={() =>
                  onSelectCluster(active ? null : cluster.cluster_id)
                }
                className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded text-xs transition-colors cursor-pointer ${
                  active
                    ? 'bg-slate-100 text-slate-950 font-semibold'
                    : 'text-slate-700 hover:bg-slate-50'
                }`}
              >
                <span className="truncate">{cluster.name}</span>
                <span className="flex items-center gap-1.5 shrink-0">
                  {cluster.has_forecast && (
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                        active
                          ? 'bg-white text-slate-600'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      Forecast
                    </span>
                  )}
                  <span className="tabular-nums text-slate-600">
                    {cluster.building_count}
                  </span>
                </span>
              </button>
            )
          })}
        </div>
      </div>

      {/* Priority Buildings List */}
      <div className="flex-1 min-h-0 flex flex-col">
        <div className="px-4 py-2.5 border-b border-slate-100 flex items-center justify-between shrink-0">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Priority Buildings
          </span>
          <span className="text-[11px] text-slate-400">
            Top {sortedPreview.length}
          </span>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
          {sortedPreview.length === 0 ? (
            <div className="p-4 text-xs text-slate-500">
              No buildings match the current filter.
            </div>
          ) : (
            sortedPreview.map((feat) => {
              const p = feat.properties
              const meta = HAZARD_META[p.hazard_level]
              const isSelected = selectedBuildingId === p.building_id
              return (
                <button
                  key={p.building_id}
                  type="button"
                  onClick={() => onSelectBuilding(feat)}
                  className={`w-full px-4 py-2.5 text-left transition-colors cursor-pointer flex items-center justify-between gap-2 ${
                    isSelected ? 'bg-slate-100' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span
                        className="h-2 w-2 rounded-full shrink-0"
                        style={{ backgroundColor: meta.color }}
                      />
                      <span className="tabular-nums text-xs font-semibold text-slate-900">
                        {p.building_id}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500 truncate pl-4">
                      {p.hazard_label}
                    </p>
                  </div>
                  <div className="text-right shrink-0 tabular-nums">
                    <div className="text-xs font-medium text-slate-900">
                      {p.net_disp_mm !== null
                        ? `${p.net_disp_mm.toFixed(1)} mm`
                        : '—'}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      Risk {p.final_risk_score?.toFixed(2) ?? '—'}
                    </div>
                  </div>
                </button>
              )
            })
          )}
        </div>
      </div>
    </aside>
  )
}
