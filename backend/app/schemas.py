"""Pydantic v2 request and response schemas for the GeoSentry API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

HazardLevel = Literal["critical", "elevated", "watchlist", "normal"]
GeometryMode = Literal["point", "polygon", "mixed"]


class HazardCounts(BaseModel):
    critical: int
    elevated: int
    watchlist: int
    normal: int


class CenterPoint(BaseModel):
    lat: float
    lon: float


class ClusterSummary(BaseModel):
    cluster_id: str
    name: str
    region: str
    building_count: int
    has_forecast: bool
    geometry_mode: GeometryMode
    date_start: str | None = None
    date_end: str | None = None
    date_count: int
    center: CenterPoint
    bounds: list[float] = Field(..., min_length=4, max_length=4)
    counts: HazardCounts
    last_updated: str


class BuildingProperties(BaseModel):
    building_id: str
    cluster_id: str
    cluster_name: str
    ps_ids: str | None = None
    unique_ps_id: str | None = None
    geometry_type: Literal["Point", "Polygon"]
    centroid_lat: float
    centroid_lon: float
    area_m2: float | None = None
    perimeter_m: float | None = None
    rectangularity: float | None = None
    ps_count: int | None = None
    join_type: str | None = None
    min_dist_m: float | None = None
    mean_coherence: float | None = None
    min_coherence: float | None = None
    vel_mean_mm_yr: float | None = None
    trend_vel_mm_yr: float | None = None
    vel_last_120d_mm_yr: float | None = None
    vel_delta_120d_mm_yr: float | None = None
    accel_full_mm_yr2: float | None = None
    net_disp_mm: float | None = None
    diff_tilt_mm_yr: float | None = None
    seasonal_amp_mm: float | None = None
    neighborhood_z_score: float | None = None
    cusum_ratio: float | None = None
    cusum_alert: bool | None = None
    changepoint_date: str | None = None
    priority_code: int | None = None
    priority_tier: str | None = None
    score_weighted: float | None = None
    lof_score: float | None = None
    final_risk_score: float | None = None
    has_forecast: bool
    status_source: Literal["forecast", "anomaly_only"]
    hazard_level: HazardLevel
    hazard_label: str
    recommended_action: str
    forecast_6m_delta_mm: float | None = None
    forecast_12m_delta_mm: float | None = None
    projected_12m_net_mm: float | None = None
    end_2020_residual_mm: float | None = None
    late_breach_95ci: bool | None = None
    selected_model: str | None = None
    detected_knot_yr: float | None = None
    backtest_rmse_mm: float | None = None


class GeoJSONGeometry(BaseModel):
    type: Literal["Point", "Polygon", "MultiPolygon"]
    coordinates: Any


class BuildingFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONGeometry
    properties: BuildingProperties


class BuildingGeoJSON(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[BuildingFeature]


class TimeseriesPoint(BaseModel):
    date: str
    disp_mm: float


class ForecastPoint(BaseModel):
    date: str
    predicted_mm: float
    lower_95_mm: float | None = None
    upper_95_mm: float | None = None


class BuildingTimeseries(BaseModel):
    building_id: str
    cluster_id: str
    ps_ids: str | None = None
    changepoint_date: str | None = None
    historical: list[TimeseriesPoint]
    forecast: list[ForecastPoint] = Field(default_factory=list)


class BuildingDetailResponse(BaseModel):
    building: BuildingFeature
    timeseries: BuildingTimeseries


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    building_id: str | None = None
    cluster_id: str | None = None
    history: list[ChatHistoryItem] = Field(default_factory=list)
    lang: Literal["auto", "en", "ar"] = "auto"
    api_key: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[str] = Field(default_factory=list)
    mode: Literal["rag", "offline_report", "placeholder"]
    context_building_id: str | None = None
    context_cluster_id: str | None = None
    images: list[str] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    model_used: str | None = None


class ChatStatusResponse(BaseModel):
    assistant_name: str = "Radar Sweep"
    has_server_api_key: bool
    default_model: str
    fast_model: str
    knowledge_chunks: int


class HealthResponse(BaseModel):
    status: str
    data_source: str
    cluster_count: int
    building_count: int


class AdminLoginRequest(BaseModel):
    password: str = Field(..., min_length=1)


class AdminLoginResponse(BaseModel):
    authenticated: bool


class AdminKnowledgeFile(BaseModel):
    name: str
    size_bytes: int


class AdminUploadLogEntry(BaseModel):
    id: str | None = None
    cluster_id: str | None = None
    uploaded_by: str
    buildings_upserted: int
    notes: str | None = None
    created_at: str | None = None


class AdminStatusResponse(BaseModel):
    data_source: str
    supabase_configured: bool
    supabase_counts: dict[str, int] | None = None
    supabase_error: str | None = None
    cluster_count: int
    building_count: int
    clusters: list[ClusterSummary] = Field(default_factory=list)
    rag_status: ChatStatusResponse
    knowledge_files: list[AdminKnowledgeFile] = Field(default_factory=list)
    recent_uploads: list[AdminUploadLogEntry] = Field(default_factory=list)


class AdminUploadResponse(BaseModel):
    status: str = "ok"
    saved_files: list[str] = Field(default_factory=list)
    clusters_processed: int
    buildings_processed: int
    supabase_synced: bool
    supabase_summary: dict[str, int] | None = None
    rag_refreshed: bool
    knowledge_chunks: int


class AdminRagRefreshResponse(BaseModel):
    status: str = "ok"
    rag_status: ChatStatusResponse
    knowledge_files: list[AdminKnowledgeFile] = Field(default_factory=list)
