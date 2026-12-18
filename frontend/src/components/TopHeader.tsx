import { Crosshair, PanelLeft, Search, X } from 'lucide-react'
import type { BasemapMode } from '../lib/constants'
import type { ClusterSummary } from '../types/geosentry'

interface TopHeaderProps {
  clusters: ClusterSummary[]
  totalBuildingCount: number
  selectedClusterId: string | null
  onSelectCluster: (clusterId: string | null) => void
  searchQuery: string
  onSearchChange: (q: string) => void
  basemap: BasemapMode
  onBasemapChange: (mode: BasemapMode) => void
  leftSidebarOpen: boolean
  onToggleLeftSidebar: () => void
  onFitView: () => void
}

const BASEMAP_OPTIONS: { id: BasemapMode; label: string }[] = [
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' },
  { id: 'satellite', label: 'Satellite' },
]

export function TopHeader({
  clusters,
  totalBuildingCount,
  selectedClusterId,
  onSelectCluster,
  searchQuery,
  onSearchChange,
  basemap,
  onBasemapChange,
  leftSidebarOpen,
  onToggleLeftSidebar,
  onFitView,
}: TopHeaderProps) {
  return (
    <header className="h-13 w-full shrink-0 border-b border-slate-200 bg-white px-3 flex items-center justify-between gap-3">
      {/* Left: Sidebar toggle + Brand */}
      <div className="flex items-center gap-2.5 min-w-0">
        <button
          type="button"
          onClick={onToggleLeftSidebar}
          title={leftSidebarOpen ? 'Hide control panel' : 'Show control panel'}
          className={`h-8 w-8 rounded-md flex items-center justify-center transition-colors cursor-pointer ${
            leftSidebarOpen
              ? 'bg-slate-900 text-white'
              : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
          }`}
        >
          <PanelLeft className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-2">
          <div className="h-7 w-7 rounded bg-slate-900 text-white flex items-center justify-center text-xs font-semibold tracking-tight font-mono">
            GS
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-sm font-semibold tracking-tight text-slate-900">
              GeoSentry
            </span>
            <span className="hidden md:inline text-xs text-slate-500 border-l border-slate-200 pl-2">
              Chiba PS-InSAR Monitor
            </span>
          </div>
        </div>
      </div>

      {/* Center: Cluster selector + Search input */}
      <div className="flex items-center gap-2 flex-1 max-w-xl justify-center">
        <select
          aria-label="Select cluster"
          value={selectedClusterId ?? ''}
          onChange={(e) => onSelectCluster(e.target.value || null)}
          className="h-8 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-900 focus:border-slate-900 focus:outline-none cursor-pointer"
        >
          <option value="">All Clusters ({totalBuildingCount})</option>
          {clusters.map((c) => (
            <option key={c.cluster_id} value={c.cluster_id}>
              {c.name} ({c.building_count})
            </option>
          ))}
        </select>

        <div className="relative flex-1 max-w-xs">
          <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search building or PS ID..."
            className="h-8 w-full rounded-md border border-slate-300 bg-white pl-8 pr-7 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => onSearchChange('')}
              aria-label="Clear search"
              className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Right: Basemap switcher + Fit View */}
      <div className="flex items-center gap-2 shrink-0">
        <div
          role="group"
          aria-label="Map style"
          className="flex items-center rounded-md bg-slate-100 p-0.5"
        >
          {BASEMAP_OPTIONS.map((opt) => {
            const active = basemap === opt.id
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => onBasemapChange(opt.id)}
                className={`px-2.5 py-1 text-xs rounded transition-colors cursor-pointer ${
                  active
                    ? 'bg-white text-slate-900 font-medium shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            )
          })}
        </div>

        <button
          type="button"
          onClick={onFitView}
          title="Zoom to active cluster bounds"
          className="h-8 px-2.5 rounded-md bg-slate-900 text-white hover:bg-slate-800 text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <Crosshair className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Fit View</span>
        </button>
      </div>
    </header>
  )
}
