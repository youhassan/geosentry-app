import { useCallback, useEffect, useMemo, useState } from 'react'
import { BuildingInspectorSidebar } from './components/BuildingInspectorSidebar'
import {
  ChatPopup,
  type ExternalChatTrigger,
} from './components/ChatPopup'
import { ControlSidebar } from './components/ControlSidebar'
import { HazardMap } from './components/HazardMap'
import { TopHeader } from './components/TopHeader'
import { fetchBuildings, fetchClusters } from './lib/api'
import type { BasemapMode } from './lib/constants'
import type {
  BuildingGeoJSON,
  BuildingGeoJSONFeature,
  BuildingProperties,
  ClusterSummary,
  HazardCounts,
  HazardLevel,
} from './types/geosentry'

function computeOverallBounds(
  clusters: ClusterSummary[],
): [number, number, number, number] | null {
  if (clusters.length === 0) return null
  let minLon = Infinity
  let minLat = Infinity
  let maxLon = -Infinity
  let maxLat = -Infinity

  for (const c of clusters) {
    minLon = Math.min(minLon, c.bounds[0])
    minLat = Math.min(minLat, c.bounds[1])
    maxLon = Math.max(maxLon, c.bounds[2])
    maxLat = Math.max(maxLat, c.bounds[3])
  }
  return [minLon, minLat, maxLon, maxLat]
}

export function App({ onNavigateAdmin }: { onNavigateAdmin?: () => void } = {}) {
  const [clusters, setClusters] = useState<ClusterSummary[]>([])
  const [allBuildings, setAllBuildings] = useState<BuildingGeoJSON>({
    type: 'FeatureCollection',
    features: [],
  })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [selectedClusterId, setSelectedClusterId] = useState<string | null>(
    null,
  )
  const [selectedHazard, setSelectedHazard] = useState<HazardLevel | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [basemap, setBasemap] = useState<BasemapMode>('satellite')
  const [leftSidebarOpen, setLeftSidebarOpen] = useState(true)
  const [chatOpen, setChatOpen] = useState(false)
  const [chatTrigger, setChatTrigger] = useState<ExternalChatTrigger | null>(
    null,
  )
  const [selectedBuilding, setSelectedBuilding] =
    useState<BuildingGeoJSONFeature | null>(null)

  const [fitBoundsTarget, setFitBoundsTarget] = useState<{
    bounds: [number, number, number, number]
    seq: number
    instant?: boolean
  } | null>(null)
  const [flyToTarget, setFlyToTarget] = useState<{
    lat: number
    lon: number
    seq: number
  } | null>(null)

  // Initial load from FastAPI backend
  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        setLoading(true)
        setError(null)
        const [clusterData, buildingData] = await Promise.all([
          fetchClusters(),
          fetchBuildings(),
        ])
        if (cancelled) return
        setClusters(clusterData)
        setAllBuildings(buildingData)

        const lastCluster =
          clusterData.length > 0 ? clusterData[clusterData.length - 1] : null
        if (lastCluster) {
          setSelectedClusterId(lastCluster.cluster_id)
          setSelectedHazard(null)
          setFitBoundsTarget({
            bounds: lastCluster.bounds,
            seq: 1,
            instant: true,
          })
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : 'Failed to load geospatial data from backend.',
          )
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [])

  const allFeaturesById = useMemo(() => {
    const map = new Map<string, BuildingGeoJSONFeature>()
    for (const f of allBuildings.features) {
      map.set(f.properties.building_id, f)
    }
    return map
  }, [allBuildings])

  const totalBuildingCount = useMemo(
    () => clusters.reduce((sum, c) => sum + c.building_count, 0),
    [clusters],
  )

  const activeCounts = useMemo<HazardCounts>(() => {
    if (selectedClusterId) {
      const found = clusters.find((c) => c.cluster_id === selectedClusterId)
      if (found) return found.counts
    }
    return clusters.reduce<HazardCounts>(
      (acc, c) => ({
        critical: acc.critical + c.counts.critical,
        elevated: acc.elevated + c.counts.elevated,
        watchlist: acc.watchlist + c.counts.watchlist,
        normal: acc.normal + c.counts.normal,
      }),
      { critical: 0, elevated: 0, watchlist: 0, normal: 0 },
    )
  }, [clusters, selectedClusterId])

  const activeTotal = useMemo(() => {
    if (selectedClusterId) {
      return (
        clusters.find((c) => c.cluster_id === selectedClusterId)
          ?.building_count ?? 0
      )
    }
    return totalBuildingCount
  }, [clusters, selectedClusterId, totalBuildingCount])

  const filteredGeoJSON = useMemo<BuildingGeoJSON>(() => {
    const q = searchQuery.trim().toLowerCase()
    const features = allBuildings.features.filter((f) => {
      const p = f.properties
      if (selectedClusterId && p.cluster_id !== selectedClusterId) return false
      if (selectedHazard && p.hazard_level !== selectedHazard) return false
      if (q) {
        const matchId = p.building_id.toLowerCase().includes(q)
        const matchPs = (p.ps_ids ?? '').toLowerCase().includes(q)
        if (!matchId && !matchPs) return false
      }
      return true
    })
    return { type: 'FeatureCollection', features }
  }, [allBuildings, selectedClusterId, selectedHazard, searchQuery])

  const triggerFitForCluster = useCallback(
    (clusterId: string | null) => {
      if (clusterId) {
        const target = clusters.find((c) => c.cluster_id === clusterId)
        if (target) {
          setFitBoundsTarget((prev) => ({
            bounds: target.bounds,
            seq: (prev?.seq ?? 0) + 1,
          }))
        }
      } else {
        const overall = computeOverallBounds(clusters)
        if (overall) {
          setFitBoundsTarget((prev) => ({
            bounds: overall,
            seq: (prev?.seq ?? 0) + 1,
          }))
        }
      }
    },
    [clusters],
  )

  const handleSelectCluster = useCallback(
    (clusterId: string | null) => {
      setSelectedClusterId(clusterId)
      setSelectedBuilding((curr) =>
        curr && clusterId && curr.properties.cluster_id !== clusterId
          ? null
          : curr,
      )
      triggerFitForCluster(clusterId)
    },
    [triggerFitForCluster],
  )

  const handleSelectBuildingFromList = useCallback(
    (feat: BuildingGeoJSONFeature) => {
      setSelectedBuilding(feat)
      setFlyToTarget((prev) => ({
        lat: feat.properties.centroid_lat,
        lon: feat.properties.centroid_lon,
        seq: (prev?.seq ?? 0) + 1,
      }))
    },
    [],
  )

  const handleSelectBuildingById = useCallback(
    (buildingId: string) => {
      const feat = allFeaturesById.get(buildingId)
      if (!feat) return
      if (
        selectedClusterId &&
        feat.properties.cluster_id !== selectedClusterId
      ) {
        setSelectedClusterId(feat.properties.cluster_id)
      }
      setSelectedHazard(null)
      setSelectedBuilding(feat)
      setFlyToTarget((prev) => ({
        lat: feat.properties.centroid_lat,
        lon: feat.properties.centroid_lon,
        seq: (prev?.seq ?? 0) + 1,
      }))
    },
    [allFeaturesById, selectedClusterId],
  )

  const handleOpenChatForBuilding = useCallback(
    (building: BuildingProperties) => {
      setChatOpen(true)
      setChatTrigger((prev) => ({
        prompt: `Explain why building ${building.building_id} has its current hazard status, summarize its radar kinematics and 2021 forecast, and state the recommended action.`,
        buildingId: building.building_id,
        clusterId: building.cluster_id,
        seq: (prev?.seq ?? 0) + 1,
      }))
    },
    [],
  )

  const selectedClusterObj = useMemo(
    () =>
      selectedClusterId
        ? (clusters.find((c) => c.cluster_id === selectedClusterId) ?? null)
        : null,
    [clusters, selectedClusterId],
  )

  return (
    <div className="h-screen w-screen flex flex-col overflow-hidden bg-white text-slate-900">
      <TopHeader
        clusters={clusters}
        totalBuildingCount={totalBuildingCount}
        selectedClusterId={selectedClusterId}
        onSelectCluster={handleSelectCluster}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        basemap={basemap}
        onBasemapChange={setBasemap}
        leftSidebarOpen={leftSidebarOpen}
        onToggleLeftSidebar={() => setLeftSidebarOpen((v) => !v)}
        chatOpen={chatOpen}
        onToggleChat={() => setChatOpen((v) => !v)}
        onNavigateAdmin={onNavigateAdmin}
      />

      <div className="flex-1 min-h-0 w-full flex overflow-hidden">
        {leftSidebarOpen && (
          <ControlSidebar
            clusters={clusters}
            selectedClusterId={selectedClusterId}
            onSelectCluster={handleSelectCluster}
            selectedHazard={selectedHazard}
            onSelectHazard={setSelectedHazard}
            activeCounts={activeCounts}
            activeTotal={activeTotal}
            visibleFeatures={filteredGeoJSON.features}
            selectedBuildingId={selectedBuilding?.properties.building_id ?? null}
            onSelectBuilding={handleSelectBuildingFromList}
          />
        )}

        <main className="flex-1 min-w-0 h-full relative bg-slate-100">
          <HazardMap
            geojson={filteredGeoJSON}
            allFeaturesById={allFeaturesById}
            basemap={basemap}
            selectedBuildingId={selectedBuilding?.properties.building_id ?? null}
            onSelectBuilding={setSelectedBuilding}
            fitBoundsTarget={fitBoundsTarget}
            flyToTarget={flyToTarget}
            onFitView={() => triggerFitForCluster(selectedClusterId)}
          />

          <ChatPopup
            open={chatOpen}
            onClose={() => setChatOpen(false)}
            selectedBuilding={selectedBuilding?.properties ?? null}
            selectedCluster={selectedClusterObj}
            onSelectBuildingById={handleSelectBuildingById}
            externalTrigger={chatTrigger}
          />

          {loading && (
            <div className="absolute inset-0 bg-white/80 flex items-center justify-center z-10">
              <div className="rounded-md border border-slate-200 bg-white px-4 py-2.5 text-xs font-medium text-slate-700">
                Loading Chiba PS-InSAR clusters...
              </div>
            </div>
          )}

          {error && (
            <div className="absolute top-3 left-3 right-3 max-w-md rounded-md border border-slate-300 bg-white p-3 z-10">
              <div className="text-xs font-semibold text-slate-900">
                Backend Connection Error
              </div>
              <p className="mt-1 text-xs text-slate-600">{error}</p>
              <p className="mt-1.5 text-[11px] tabular-nums text-slate-500">
                Start FastAPI on port 8000 to load live cluster data.
              </p>
            </div>
          )}
        </main>

        {selectedBuilding && (
          <BuildingInspectorSidebar
            building={selectedBuilding.properties}
            onClose={() => setSelectedBuilding(null)}
            onOpenChatForBuilding={handleOpenChatForBuilding}
          />
        )}
      </div>
    </div>
  )
}

export default App
