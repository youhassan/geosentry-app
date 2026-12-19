export type HazardLevel = 'critical' | 'elevated' | 'watchlist' | 'normal'

export type GeometryMode = 'point' | 'polygon' | 'mixed'

export interface HazardCounts {
  critical: number
  elevated: number
  watchlist: number
  normal: number
}

export interface ClusterSummary {
  cluster_id: string
  name: string
  region: string
  building_count: number
  has_forecast: boolean
  geometry_mode: GeometryMode
  date_start: string | null
  date_end: string | null
  date_count: number
  center: {
    lat: number
    lon: number
  }
  bounds: [number, number, number, number]
  counts: HazardCounts
  last_updated: string
}

export interface BuildingProperties {
  building_id: string
  cluster_id: string
  cluster_name: string
  ps_ids: string | null
  unique_ps_id: string | null
  geometry_type: 'Point' | 'Polygon'
  centroid_lat: number
  centroid_lon: number
  area_m2: number | null
  perimeter_m: number | null
  rectangularity: number | null
  ps_count: number | null
  join_type: string | null
  min_dist_m: number | null
  mean_coherence: number | null
  min_coherence: number | null
  vel_mean_mm_yr: number | null
  trend_vel_mm_yr: number | null
  vel_last_120d_mm_yr: number | null
  vel_delta_120d_mm_yr: number | null
  accel_full_mm_yr2: number | null
  net_disp_mm: number | null
  diff_tilt_mm_yr: number | null
  seasonal_amp_mm: number | null
  neighborhood_z_score: number | null
  cusum_ratio: number | null
  cusum_alert: boolean | null
  changepoint_date: string | null
  priority_code: number | null
  priority_tier: string | null
  score_weighted: number | null
  lof_score: number | null
  final_risk_score: number | null
  has_forecast: boolean
  status_source: 'forecast' | 'anomaly_only'
  hazard_level: HazardLevel
  hazard_label: string
  recommended_action: string
  forecast_6m_delta_mm: number | null
  forecast_12m_delta_mm: number | null
  projected_12m_net_mm: number | null
  end_2020_residual_mm: number | null
  late_breach_95ci: boolean | null
  selected_model: string | null
  detected_knot_yr: number | null
  backtest_rmse_mm: number | null
}

export interface BuildingGeoJSONFeature {
  type: 'Feature'
  geometry: {
    type: 'Point' | 'Polygon' | 'MultiPolygon'
    coordinates: unknown
  }
  properties: BuildingProperties
}

export interface BuildingGeoJSON {
  type: 'FeatureCollection'
  features: BuildingGeoJSONFeature[]
}

export interface TimeseriesPoint {
  date: string
  disp_mm: number
}

export interface ForecastPoint {
  date: string
  predicted_mm: number
  lower_95_mm?: number | null
  upper_95_mm?: number | null
}

export interface BuildingTimeseries {
  building_id: string
  cluster_id: string
  ps_ids: string | null
  changepoint_date: string | null
  historical: TimeseriesPoint[]
  forecast: ForecastPoint[]
}

export interface BuildingDetailResponse {
  building: BuildingGeoJSONFeature
  timeseries: BuildingTimeseries
}

export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatRequest {
  message: string
  building_id?: string | null
  cluster_id?: string | null
  history?: ChatHistoryItem[]
  lang?: 'auto' | 'en' | 'ar'
  api_key?: string | null
}

export interface ChatResponse {
  answer: string
  sources: string[]
  mode: 'rag' | 'offline_report' | 'placeholder'
  context_building_id: string | null
  context_cluster_id: string | null
  images?: string[]
  tools_used?: string[]
  model_used?: string | null
}

export interface ChatStatusResponse {
  assistant_name: string
  has_server_api_key: boolean
  default_model: string
  fast_model: string
  knowledge_chunks: number
}

export interface AdminKnowledgeFile {
  name: string
  size_bytes: number
}

export interface AdminUploadLogEntry {
  id: string | null
  cluster_id: string | null
  uploaded_by: string
  buildings_upserted: number
  notes: string | null
  created_at: string | null
}

export interface AdminStatusResponse {
  data_source: string
  supabase_configured: boolean
  supabase_counts: Record<string, number> | null
  supabase_error: string | null
  cluster_count: number
  building_count: number
  clusters: ClusterSummary[]
  rag_status: ChatStatusResponse
  knowledge_files: AdminKnowledgeFile[]
  recent_uploads: AdminUploadLogEntry[]
}

export interface AdminUploadResponse {
  status: string
  saved_files: string[]
  clusters_processed: number
  buildings_processed: number
  supabase_synced: boolean
  supabase_summary: Record<string, number> | null
  rag_refreshed: boolean
  knowledge_chunks: number
}

export interface AdminRagRefreshResponse {
  status: string
  rag_status: ChatStatusResponse
  knowledge_files: AdminKnowledgeFile[]
}
