import { useEffect, useRef } from 'react'
import maplibregl, {
  type ExpressionSpecification,
  type GeoJSONSource,
  type IControl,
  type LngLatBoundsLike,
} from 'maplibre-gl'
import {
  getBasemapStyle,
  HAZARD_META,
  type BasemapMode,
} from '../lib/constants'
import type {
  BuildingGeoJSON,
  BuildingGeoJSONFeature,
  HazardLevel,
} from '../types/geosentry'

interface HazardMapProps {
  geojson: BuildingGeoJSON
  allFeaturesById: Map<string, BuildingGeoJSONFeature>
  basemap: BasemapMode
  selectedBuildingId: string | null
  onSelectBuilding: (feature: BuildingGeoJSONFeature | null) => void
  fitBoundsTarget: {
    bounds: [number, number, number, number]
    seq: number
    instant?: boolean
  } | null
  flyToTarget: {
    lat: number
    lon: number
    seq: number
  } | null
  onFitView: () => void
}

const SOURCE_ID = 'geosentry-buildings'
const LAYER_POLY_FILL = 'buildings-polygon-fill'
const LAYER_POLY_LINE = 'buildings-polygon-line'
const LAYER_POINT_RING = 'buildings-point-ring'
const LAYER_POINT_CIRCLE = 'buildings-point-circle'
const INTERACTIVE_LAYERS = [LAYER_POLY_FILL, LAYER_POINT_CIRCLE]

const HAZARD_COLOR_EXPR: ExpressionSpecification = [
  'match',
  ['get', 'hazard_level'],
  'critical',
  HAZARD_META.critical.color,
  'elevated',
  HAZARD_META.elevated.color,
  'watchlist',
  HAZARD_META.watchlist.color,
  HAZARD_META.normal.color,
]

function createPopupContent(
  buildingId: string,
  hazardLevel: HazardLevel,
  hazardLabel: string,
  netDisp: number | null,
  riskScore: number | null,
): HTMLElement {
  const meta = HAZARD_META[hazardLevel] ?? HAZARD_META.normal

  const root = document.createElement('div')
  root.className = 'min-w-[180px]'

  const top = document.createElement('div')
  top.className = 'flex items-center justify-between gap-3'

  const idSpan = document.createElement('span')
  idSpan.className = 'tabular-nums text-xs font-semibold text-slate-900'
  idSpan.textContent = buildingId

  const dispSpan = document.createElement('span')
  dispSpan.className = 'tabular-nums text-xs font-medium text-slate-700'
  dispSpan.textContent =
    netDisp !== null && !Number.isNaN(netDisp)
      ? `${netDisp.toFixed(1)} mm`
      : '—'

  top.appendChild(idSpan)
  top.appendChild(dispSpan)

  const statusRow = document.createElement('div')
  statusRow.className = 'mt-1 flex items-center gap-1.5'

  const dot = document.createElement('span')
  dot.className = 'h-2 w-2 rounded-full shrink-0'
  dot.style.backgroundColor = meta.color

  const labelSpan = document.createElement('span')
  labelSpan.className = 'text-[11px] text-slate-600 leading-tight'
  labelSpan.textContent = hazardLabel

  statusRow.appendChild(dot)
  statusRow.appendChild(labelSpan)

  root.appendChild(top)
  root.appendChild(statusRow)

  if (riskScore !== null && !Number.isNaN(riskScore)) {
    const riskRow = document.createElement('div')
    riskRow.className = 'mt-1 text-[10px] tabular-nums text-slate-500'
    riskRow.textContent = `Risk score: ${riskScore.toFixed(3)}`
    root.appendChild(riskRow)
  }

  return root
}

class FitViewControl implements IControl {
  private container: HTMLDivElement | null = null
  private onClick: () => void

  constructor(onClick: () => void) {
    this.onClick = onClick
  }

  onAdd(): HTMLElement {
    const group = document.createElement('div')
    group.className = 'maplibregl-ctrl maplibregl-ctrl-group'

    const btn = document.createElement('button')
    btn.type = 'button'
    btn.className = 'geosentry-fit-ctrl-btn'
    btn.title = 'Fit view'
    btn.setAttribute('aria-label', 'Fit view')
    btn.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="22" y1="12" x2="18" y2="12"/><line x1="6" y1="12" x2="2" y2="12"/><line x1="12" y1="6" x2="12" y2="2"/><line x1="12" y1="22" x2="12" y2="18"/></svg>'
    btn.addEventListener('click', () => {
      this.onClick()
    })

    group.appendChild(btn)
    this.container = group
    return group
  }

  onRemove(): void {
    this.container?.remove()
    this.container = null
  }
}

export function HazardMap({
  geojson,
  allFeaturesById,
  basemap,
  selectedBuildingId,
  onSelectBuilding,
  fitBoundsTarget,
  flyToTarget,
  onFitView,
}: HazardMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const popupRef = useRef<maplibregl.Popup | null>(null)
  const currentBasemapRef = useRef<BasemapMode>(basemap)
  const styleReadyRef = useRef(false)

  const geojsonRef = useRef<BuildingGeoJSON>(geojson)
  const selectedIdRef = useRef<string | null>(selectedBuildingId)
  const featuresByIdRef = useRef(allFeaturesById)
  const onSelectRef = useRef(onSelectBuilding)
  const onFitViewRef = useRef(onFitView)

  geojsonRef.current = geojson
  selectedIdRef.current = selectedBuildingId
  featuresByIdRef.current = allFeaturesById
  onSelectRef.current = onSelectBuilding
  onFitViewRef.current = onFitView

  const syncLayers = (map: maplibregl.Map) => {
    if (!styleReadyRef.current) return

    const selId = selectedIdRef.current ?? ''
    const mode = currentBasemapRef.current
    const ringColor = mode === 'light' ? '#0F172A' : '#FFFFFF'
    const basePolyOpacity = mode === 'satellite' ? 0.56 : 0.78
    const selPolyOpacity = mode === 'satellite' ? 0.84 : mode === 'dark' ? 0.95 : 0.94
    const basePolyOutline =
      mode === 'light'
        ? '#1E293B'
        : mode === 'dark'
          ? 'rgba(255,255,255,0.65)'
          : '#FFFFFF'
    const basePolyWidth =
      mode === 'satellite' ? 1.1 : mode === 'dark' ? 0.8 : 0.75

    const existingSource = map.getSource(SOURCE_ID) as GeoJSONSource | undefined
    if (!existingSource) {
      map.addSource(SOURCE_ID, {
        type: 'geojson',
        data: geojsonRef.current as unknown as Parameters<
          GeoJSONSource['setData']
        >[0],
      })
    } else {
      existingSource.setData(
        geojsonRef.current as unknown as Parameters<
          GeoJSONSource['setData']
        >[0],
      )
    }

    if (!map.getLayer(LAYER_POLY_FILL)) {
      map.addLayer({
        id: LAYER_POLY_FILL,
        type: 'fill',
        source: SOURCE_ID,
        filter: [
          'in',
          ['geometry-type'],
          ['literal', ['Polygon', 'MultiPolygon']],
        ],
        paint: {
          'fill-color': HAZARD_COLOR_EXPR,
          'fill-opacity': [
            'case',
            ['==', ['get', 'building_id'], selId],
            selPolyOpacity,
            basePolyOpacity,
          ],
        },
      })
    } else {
      map.setPaintProperty(LAYER_POLY_FILL, 'fill-opacity', [
        'case',
        ['==', ['get', 'building_id'], selId],
        selPolyOpacity,
        basePolyOpacity,
      ])
    }

    if (!map.getLayer(LAYER_POLY_LINE)) {
      map.addLayer({
        id: LAYER_POLY_LINE,
        type: 'line',
        source: SOURCE_ID,
        filter: [
          'in',
          ['geometry-type'],
          ['literal', ['Polygon', 'MultiPolygon']],
        ],
        paint: {
          'line-color': basePolyOutline,
          'line-width': basePolyWidth,
        },
      })
    } else {
      map.setPaintProperty(LAYER_POLY_LINE, 'line-color', basePolyOutline)
      map.setPaintProperty(LAYER_POLY_LINE, 'line-width', basePolyWidth)
    }

    const selPolyLayerId = 'buildings-polygon-selected-line'
    if (!map.getLayer(selPolyLayerId)) {
      map.addLayer({
        id: selPolyLayerId,
        type: 'line',
        source: SOURCE_ID,
        filter: [
          'all',
          ['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]],
          ['==', ['get', 'building_id'], selId],
        ],
        paint: {
          'line-color': ringColor,
          'line-width': 2.5,
        },
      })
    } else {
      map.setFilter(selPolyLayerId, [
        'all',
        ['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]],
        ['==', ['get', 'building_id'], selId],
      ])
      map.setPaintProperty(selPolyLayerId, 'line-color', ringColor)
    }

    if (!map.getLayer(LAYER_POINT_CIRCLE)) {
      map.addLayer({
        id: LAYER_POINT_CIRCLE,
        type: 'circle',
        source: SOURCE_ID,
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            10,
            4.5,
            15,
            7,
            18,
            10,
          ],
          'circle-color': HAZARD_COLOR_EXPR,
          'circle-stroke-color': '#FFFFFF',
          'circle-stroke-width': 1.5,
        },
      })
    }

    if (!map.getLayer(LAYER_POINT_RING)) {
      map.addLayer({
        id: LAYER_POINT_RING,
        type: 'circle',
        source: SOURCE_ID,
        filter: [
          'all',
          ['==', ['geometry-type'], 'Point'],
          ['==', ['get', 'building_id'], selId],
        ],
        paint: {
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            10,
            8,
            15,
            12,
            18,
            15.5,
          ],
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': ringColor,
          'circle-stroke-width': 2.5,
        },
      })
    } else {
      map.setFilter(LAYER_POINT_RING, [
        'all',
        ['==', ['geometry-type'], 'Point'],
        ['==', ['get', 'building_id'], selId],
      ])
      map.setPaintProperty(LAYER_POINT_RING, 'circle-stroke-color', ringColor)
    }
  }

  // Initialize MapLibre instance once
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const map = new maplibregl.Map({
      container,
      style: getBasemapStyle(currentBasemapRef.current),
      center: [140.28, 35.58],
      zoom: 11,
      attributionControl: { compact: true },
    })

    map.addControl(
      new maplibregl.NavigationControl({ showCompass: true }),
      'top-right',
    )
    map.addControl(
      new FitViewControl(() => onFitViewRef.current()),
      'top-right',
    )
    map.addControl(
      new maplibregl.ScaleControl({ maxWidth: 110, unit: 'metric' }),
      'bottom-left',
    )

    const popup = new maplibregl.Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 10,
      className: 'geosentry-hover-popup',
    })
    popupRef.current = popup

    map.on('style.load', () => {
      styleReadyRef.current = true
      syncLayers(map)
    })

    map.on('styledata', () => {
      if (styleReadyRef.current && !map.getSource(SOURCE_ID)) {
        syncLayers(map)
      }
    })

    map.on('dragstart', () => {
      container.classList.add('is-dragging')
      popup.remove()
    })

    map.on('dragend', () => {
      container.classList.remove('is-dragging')
    })

    map.on('mousemove', (e) => {
      const activeLayers = INTERACTIVE_LAYERS.filter((id) =>
        Boolean(map.getLayer(id)),
      )
      if (activeLayers.length === 0) return

      const hits = map.queryRenderedFeatures(e.point, { layers: activeLayers })
      if (!hits.length) {
        container.classList.remove('is-feature-hover')
        popup.remove()
        return
      }

      container.classList.add('is-feature-hover')
      const rawProps = hits[0].properties ?? {}
      const bid = String(rawProps.building_id ?? '')
      const fullFeat = featuresByIdRef.current.get(bid)
      const props = fullFeat?.properties

      const content = createPopupContent(
        bid,
        (props?.hazard_level ?? rawProps.hazard_level ?? 'normal') as HazardLevel,
        String(props?.hazard_label ?? rawProps.hazard_label ?? ''),
        props?.net_disp_mm ??
          (rawProps.net_disp_mm !== undefined
            ? Number(rawProps.net_disp_mm)
            : null),
        props?.final_risk_score ??
          (rawProps.final_risk_score !== undefined
            ? Number(rawProps.final_risk_score)
            : null),
      )

      const coords: [number, number] = props
        ? [props.centroid_lon, props.centroid_lat]
        : [e.lngLat.lng, e.lngLat.lat]

      popup.setLngLat(coords).setDOMContent(content).addTo(map)
    })

    map.on('click', (e) => {
      const activeLayers = INTERACTIVE_LAYERS.filter((id) =>
        Boolean(map.getLayer(id)),
      )
      if (activeLayers.length === 0) return

      const hits = map.queryRenderedFeatures(e.point, { layers: activeLayers })
      if (!hits.length) return

      const bid = String(hits[0].properties?.building_id ?? '')
      const fullFeat = featuresByIdRef.current.get(bid)
      if (fullFeat) {
        onSelectRef.current(fullFeat)
      }
    })

    const resizeObserver = new ResizeObserver(() => {
      map.resize()
    })
    resizeObserver.observe(container)

    mapRef.current = map

    return () => {
      styleReadyRef.current = false
      resizeObserver.disconnect()
      popup.remove()
      map.remove()
      mapRef.current = null
    }
  }, [])

  // Handle basemap switch while preserving active polygons & camera
  useEffect(() => {
    const map = mapRef.current
    if (!map || currentBasemapRef.current === basemap) return
    currentBasemapRef.current = basemap
    styleReadyRef.current = false
    map.setStyle(getBasemapStyle(basemap), { diff: false })
  }, [basemap])

  // Sync GeoJSON data and selected highlight
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleReadyRef.current) return
    syncLayers(map)
  }, [geojson, selectedBuildingId])

  // Fit bounds on initial open (instant) or cluster switch / Fit View (animated)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !fitBoundsTarget) return
    map.resize()
    const [minLon, minLat, maxLon, maxLat] = fitBoundsTarget.bounds
    const bounds: LngLatBoundsLike = [
      [minLon, minLat],
      [maxLon, maxLat],
    ]
    map.fitBounds(bounds, {
      padding: 64,
      maxZoom: 18,
      duration: fitBoundsTarget.instant ? 0 : 650,
    })
  }, [fitBoundsTarget])

  // Smooth flyTo when selecting a building from list/search
  useEffect(() => {
    const map = mapRef.current
    if (!map || !flyToTarget) return
    map.flyTo({
      center: [flyToTarget.lon, flyToTarget.lat],
      zoom: Math.max(map.getZoom(), 18),
      duration: 550,
    })
  }, [flyToTarget])

  return (
    <div
      ref={containerRef}
      data-basemap={basemap}
      className="geosentry-map h-full w-full"
    />
  )
}
