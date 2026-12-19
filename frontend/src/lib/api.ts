import type {
  AdminRagRefreshResponse,
  AdminStatusResponse,
  AdminUploadResponse,
  BuildingDetailResponse,
  BuildingGeoJSON,
  ChatRequest,
  ChatResponse,
  ChatStatusResponse,
  ClusterSummary,
  HazardLevel,
} from '../types/geosentry'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export function resolveApiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) return path
  return `${API_BASE}${path}`
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init)
  if (!res.ok) {
    const detail = await res.text().catch(() => res.statusText)
    throw new Error(`API ${res.status}: ${detail}`)
  }
  return res.json() as Promise<T>
}

export async function fetchClusters(): Promise<ClusterSummary[]> {
  return requestJson<ClusterSummary[]>('/api/clusters')
}

export async function fetchBuildings(params?: {
  cluster_id?: string | null
  hazard_level?: HazardLevel | null
  search?: string | null
}): Promise<BuildingGeoJSON> {
  const query = new URLSearchParams()
  if (params?.cluster_id) query.set('cluster_id', params.cluster_id)
  if (params?.hazard_level) query.set('hazard_level', params.hazard_level)
  if (params?.search) query.set('search', params.search)
  const qs = query.toString()
  return requestJson<BuildingGeoJSON>(`/api/buildings${qs ? `?${qs}` : ''}`)
}

export async function fetchBuildingDetail(
  buildingId: string,
): Promise<BuildingDetailResponse> {
  return requestJson<BuildingDetailResponse>(
    `/api/buildings/${encodeURIComponent(buildingId)}`,
  )
}

export async function fetchChatStatus(): Promise<ChatStatusResponse> {
  return requestJson<ChatStatusResponse>('/api/chat/status')
}

export async function sendChatMessage(
  payload: ChatRequest,
): Promise<ChatResponse> {
  return requestJson<ChatResponse>('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function adminLogin(password: string): Promise<{ authenticated: boolean }> {
  return requestJson<{ authenticated: boolean }>('/api/admin/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  })
}

export async function fetchAdminStatus(
  password: string,
): Promise<AdminStatusResponse> {
  return requestJson<AdminStatusResponse>('/api/admin/status', {
    headers: { 'X-Admin-Password': password },
  })
}

export async function uploadAdminDataset(
  password: string,
  formData: FormData,
): Promise<AdminUploadResponse> {
  return requestJson<AdminUploadResponse>('/api/admin/upload', {
    method: 'POST',
    headers: { 'X-Admin-Password': password },
    body: formData,
  })
}

export async function syncLocalToSupabase(
  password: string,
  options?: { reprocess?: boolean; uploaded_by?: string; notes?: string; refresh_rag?: boolean },
): Promise<AdminUploadResponse> {
  const form = new FormData()
  form.set('reprocess', String(options?.reprocess ?? false))
  form.set('uploaded_by', options?.uploaded_by ?? 'admin')
  form.set('notes', options?.notes ?? 'Manual admin sync from local processed dataset')
  form.set('refresh_rag', String(options?.refresh_rag ?? true))
  return requestJson<AdminUploadResponse>('/api/admin/sync-supabase', {
    method: 'POST',
    headers: { 'X-Admin-Password': password },
    body: form,
  })
}

export async function refreshAdminRag(
  password: string,
): Promise<AdminRagRefreshResponse> {
  return requestJson<AdminRagRefreshResponse>('/api/admin/rag/refresh', {
    method: 'POST',
    headers: { 'X-Admin-Password': password },
  })
}

export async function uploadAdminKnowledge(
  password: string,
  file: File,
): Promise<AdminRagRefreshResponse> {
  const form = new FormData()
  form.set('file', file)
  return requestJson<AdminRagRefreshResponse>('/api/admin/rag/knowledge', {
    method: 'POST',
    headers: { 'X-Admin-Password': password },
    body: form,
  })
}
