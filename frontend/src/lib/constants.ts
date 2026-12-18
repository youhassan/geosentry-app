import type { StyleSpecification } from 'maplibre-gl'
import type { HazardLevel } from '../types/geosentry'

export type BasemapMode = 'light' | 'dark' | 'satellite'

export const HAZARD_META: Record<
  HazardLevel,
  {
    color: string
    shortLabel: string
    description: string
  }
> = {
  critical: {
    color: '#DC2626',
    shortLabel: 'Critical',
    description: 'Active accelerating hazard or P1 direct radar anomaly',
  },
  elevated: {
    color: '#EA580C',
    shortLabel: 'Elevated / Stabilized',
    description: 'Historical stabilized settlement or P2 fallback anomaly',
  },
  watchlist: {
    color: '#D97706',
    shortLabel: 'Watchlist',
    description: 'Moderate or emerging subsidence drift',
  },
  normal: {
    color: '#16A34A',
    shortLabel: 'Normal / Stable',
    description: 'Stable within normal seasonal oscillation',
  },
}

export const HAZARD_ORDER: HazardLevel[] = [
  'critical',
  'elevated',
  'watchlist',
  'normal',
]

export const SATELLITE_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    'esri-world-imagery': {
      type: 'raster',
      tiles: [
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      ],
      tileSize: 256,
      maxzoom: 19,
      attribution: 'Tiles © Esri',
    },
    'carto-labels': {
      type: 'raster',
      tiles: [
        'https://basemaps.cartocdn.com/dark_only_labels/{z}/{x}/{y}@2x.png',
      ],
      tileSize: 256,
      maxzoom: 19,
      attribution: '© OpenStreetMap contributors © CARTO',
    },
  },
  layers: [
    {
      id: 'esri-world-imagery-layer',
      type: 'raster',
      source: 'esri-world-imagery',
      minzoom: 0,
      maxzoom: 22,
    },
    {
      id: 'carto-labels-layer',
      type: 'raster',
      source: 'carto-labels',
      minzoom: 0,
      maxzoom: 22,
    },
  ],
}

export function getBasemapStyle(mode: BasemapMode): string | StyleSpecification {
  if (mode === 'light') {
    return 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json'
  }
  if (mode === 'dark') {
    return 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json'
  }
  return SATELLITE_STYLE
}
