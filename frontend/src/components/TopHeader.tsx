import { Bot, PanelLeft, Search, ShieldCheck, X } from 'lucide-react'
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
  chatOpen: boolean
  onToggleChat: () => void
  onNavigateAdmin?: () => void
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
  chatOpen,
  onToggleChat,
  onNavigateAdmin,
}: TopHeaderProps) {
  return (
    <header className="h-13 w-full shrink-0 border-b border-slate-200 bg-white px-3 grid grid-cols-[1fr_auto_1fr] items-center gap-3">
      {/* Left: Sidebar toggle + Searchbar */}
      <div className="flex items-center gap-2 min-w-0 justify-self-start w-full max-w-xs">
        <button
          type="button"
          onClick={onToggleLeftSidebar}
          title={leftSidebarOpen ? 'Hide control panel' : 'Show control panel'}
          className={`h-8 w-8 shrink-0 rounded-md flex items-center justify-center transition-colors cursor-pointer ${
            leftSidebarOpen
              ? 'bg-slate-900 text-white'
              : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
          }`}
        >
          <PanelLeft className="h-4 w-4" />
        </button>

        <div className="relative flex-1 min-w-0">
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

      {/* Center: Cluster selector */}
      <div className="justify-self-center">
        <select
          aria-label="Select cluster"
          value={selectedClusterId ?? ''}
          onChange={(e) => onSelectCluster(e.target.value || null)}
          className="h-8 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium text-slate-900 focus:border-slate-900 focus:outline-none cursor-pointer"
        >
          <option value="">All Clusters ({totalBuildingCount})</option>
          {clusters.map((c) => (
            <option key={c.cluster_id} value={c.cluster_id}>
              {c.name} ({c.building_count})
            </option>
          ))}
        </select>
      </div>

      {/* Right: Basemap switcher + Radar Sweep AI Assistant toggle */}
      <div className="flex items-center gap-2 shrink-0 justify-self-end">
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
          onClick={onToggleChat}
          aria-label="Toggle Radar Sweep AI assistant"
          aria-expanded={chatOpen}
          title="Radar Sweep AI Assistant"
          className={`h-8 w-8 rounded-md flex items-center justify-center transition-colors cursor-pointer ${
            chatOpen
              ? 'bg-slate-900 text-white'
              : 'bg-slate-100 text-slate-800 hover:bg-slate-200'
          }`}
        >
          <Bot className="h-4 w-4" />
        </button>

        {onNavigateAdmin && (
          <button
            type="button"
            onClick={onNavigateAdmin}
            aria-label="Open Admin Panel"
            title="Admin Panel (/admin)"
            className="h-8 w-8 rounded-md flex items-center justify-center bg-slate-100 text-slate-700 hover:bg-slate-200 transition-colors cursor-pointer"
          >
            <ShieldCheck className="h-4 w-4" />
          </button>
        )}
      </div>
    </header>
  )
}
