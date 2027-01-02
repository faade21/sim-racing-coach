import { getCurrentLanguage } from './i18n'
import type {
  AISettingsPublic,
  AISettingsUpdate,
  AuthMeResponse,
  CoachDebriefResponse,
  FirstSetupPayload,
  GT7UDPStatus,
  GT7UDPUpdate,
  ImportedReferenceLap,
  LapComparisonResponse,
  LapSummary,
  LiveStatus,
  RaceAlert,
  RaceConfig,
  RaceStrategyState,
  SessionFilterOptions,
  SessionSummary,
  TacticalPlanResponse,
} from './types'

const TOKEN_STORAGE_KEY = 'simcoach_auth_token_v1'
const _mediaBlobCache = new Map<string, string>()
const _mediaInflight = new Map<string, Promise<string>>()
const MAX_MEDIA_CACHE_ENTRIES = 64

export function clearAuthorizedMediaCache(): void {
  for (const blobUrl of _mediaBlobCache.values()) {
    try {
      URL.revokeObjectURL(blobUrl)
    } catch {
      // ignore
    }
  }
  _mediaBlobCache.clear()
  _mediaInflight.clear()
}

export async function resolveAuthorizedMediaUrl(url: string | null | undefined): Promise<string> {
  if (!url) return ''
  const token = getAuthToken()
  if (!token || !url.startsWith('/api/')) {
    return url
  }
  const cacheKey = `${token.slice(0, 12)}:${url}`
  const cached = _mediaBlobCache.get(cacheKey)
  if (cached) return cached

  const pending = _mediaInflight.get(cacheKey)
  if (pending) return pending

  const p = (async () => {
    try {
      const res = await fetch(url, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!res.ok) return ''
      const blob = await res.blob()
      const objectUrl = URL.createObjectURL(blob)
      if (_mediaBlobCache.size >= MAX_MEDIA_CACHE_ENTRIES) {
        const oldestKey = _mediaBlobCache.keys().next().value
        if (oldestKey) {
          const oldestVal = _mediaBlobCache.get(oldestKey)
          _mediaBlobCache.delete(oldestKey)
          if (oldestVal) {
            try {
              URL.revokeObjectURL(oldestVal)
            } catch {
              // ignore
            }
          }
        }
      }
      _mediaBlobCache.set(cacheKey, objectUrl)
      return objectUrl
    } catch {
      return ''
    } finally {
      _mediaInflight.delete(cacheKey)
    }
  })()

  _mediaInflight.set(cacheKey, p)
  return p
}

export function getAuthToken(): string {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setAuthToken(token: string): void {
  clearAuthorizedMediaCache()
  try {
    if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token)
    else localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // ignore
  }
}

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const token = getAuthToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-App-Language': getCurrentLanguage(),
    ...((options?.headers as Record<string, string>) || {}),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await fetch(url, {
    ...options,
    headers,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  authMe: () => req<AuthMeResponse>('/api/auth/me'),

  authLogin: async (username: string, password: string) => {
    const res = await req<{ token: string; username: string; role: string }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    setAuthToken(res.token)
    return res
  },

  authLogout: async () => {
    try {
      await req<{ ok: boolean }>('/api/auth/logout', { method: 'POST' })
    } finally {
      setAuthToken('')
    }
  },

  authConfigure: (patch: {
    auth_enabled?: boolean
    allow_public_spectator?: boolean
    driver_username?: string
    driver_password?: string
  }) =>
    req<AuthMeResponse>('/api/auth/config', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  authFirstSetup: async (payload: FirstSetupPayload) => {
    const res = await req<{ token: string | null; auth: AuthMeResponse }>('/api/auth/first-setup', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    if (res.token) {
      setAuthToken(res.token)
    }
    return res
  },

  authCreateUser: (username: string, password: string, role: 'driver' | 'spectator') =>
    req<AuthMeResponse>('/api/auth/users', {
      method: 'POST',
      body: JSON.stringify({ username, password, role }),
    }),

  authRenameUser: (username: string, new_username: string) =>
    req<AuthMeResponse>(`/api/auth/users/${encodeURIComponent(username)}`, {
      method: 'PATCH',
      body: JSON.stringify({ new_username }),
    }),

  authDeleteUser: (username: string) =>
    req<AuthMeResponse>(`/api/auth/users/${encodeURIComponent(username)}`, {
      method: 'DELETE',
    }),

  setActiveRigDriver: (driver_name: string) =>
    req<AuthMeResponse>('/api/auth/rig-driver', {
      method: 'PUT',
      body: JSON.stringify({ driver_name }),
    }),

  addRigDriver: (driver_name: string) =>
    req<AuthMeResponse>('/api/auth/rig-drivers', {
      method: 'POST',
      body: JSON.stringify({ driver_name }),
    }),

  removeRigDriver: (driver_name: string) =>
    req<AuthMeResponse>(`/api/auth/rig-drivers/${encodeURIComponent(driver_name)}`, {
      method: 'DELETE',
    }),

  getLiveStatus: () => req<LiveStatus>('/api/live'),

  switchSimHubGame: (game: string, force = false) =>
    req<{ ok: boolean; game_code: string; display_name: string; message: string }>(
      '/api/simhub/switch-game',
      {
        method: 'POST',
        body: JSON.stringify({ game, force }),
      }
    ),

  getGT7CatalogStatus: () =>
    req<{
      cars_count: number
      tracks_count: number
      using_local_override: boolean
      last_checked_utc: string
      last_updated_utc: string
      source: string
      auto_refresh_days: number
    }>('/api/gt7/catalog'),

  refreshGT7Catalog: () =>
    req<{
      ok: boolean
      updated: boolean
      cars_count: number
      tracks_count: number
      backfilled_sessions: number
      last_updated_utc: string
      message: string
    }>('/api/gt7/catalog/refresh', { method: 'POST' }),

  getTrackDataCatalogStatus: () =>
    req<{
      manifest_tracks_count: number
      cached_tracks_count: number
      last_checked_utc: string
      last_updated_utc: string
      source: string
      license: string
      auto_refresh_days: number
    }>('/api/tracks/catalog'),

  refreshTrackDataCatalog: () =>
    req<{
      ok: boolean
      updated: boolean
      manifest_tracks_count: number
      cached_tracks_count: number
      last_updated_utc: string
      source: string
      license: string
      message: string
    }>('/api/tracks/catalog/refresh', { method: 'POST' }),

  toggleRadio: (enabled: boolean) =>
    req<{ radio_enabled: boolean }>('/api/live/radio', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),

  saveGeminiKey: (gemini_api_key: string) =>
    req<{ gemini_configured: boolean }>('/api/settings/gemini-key', {
      method: 'POST',
      body: JSON.stringify({ gemini_api_key }),
    }),

  getAISettings: () => req<AISettingsPublic>('/api/settings/ai'),

  updateAISettings: (patch: AISettingsUpdate) =>
    req<AISettingsPublic>('/api/settings/ai', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  getGT7UDPSettings: () => req<GT7UDPStatus>('/api/settings/gt7-udp'),

  updateGT7UDPSettings: (patch: GT7UDPUpdate) =>
    req<GT7UDPStatus>('/api/settings/gt7-udp', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  testLLM: () =>
    req<{ ok: boolean; provider: string; model: string; latency_ms: number; message: string }>(
      '/api/settings/test-llm',
      { method: 'POST' }
    ),

  testRadio: (sample_text?: string) =>
    req<{
      ok: boolean
      audio_url: string | null
      voice_name: string
      preset: string
      backend_used?: string
      message: string
    }>('/api/settings/test-radio', {
      method: 'POST',
      body: JSON.stringify(sample_text ? { sample_text } : {}),
    }),

  getLocalTtsStatus: (lang?: 'de' | 'en') =>
    req<{
      available: boolean
      voice: string
      downloaded: boolean
      loaded: boolean
      downloading: boolean
      status: 'unavailable' | 'downloading' | 'loaded' | 'ready' | 'error' | 'not_downloaded'
      last_error: string
      models_dir: string
    }>(lang ? `/api/radio/local-tts/status?lang=${lang}` : '/api/radio/local-tts/status'),

  downloadLocalTtsVoice: (lang?: 'de' | 'en') =>
    req<{
      ok: boolean
      available: boolean
      voice: string
      downloaded: boolean
      loaded: boolean
      downloading: boolean
      status: 'unavailable' | 'downloading' | 'loaded' | 'ready' | 'error' | 'not_downloaded'
      last_error: string
      models_dir: string
    }>(lang ? `/api/radio/local-tts/download?lang=${lang}` : '/api/radio/local-tts/download', {
      method: 'POST',
    }),

  listSessions: (
    game?: string,
    driver?: string,
    dateFrom?: string,
    dateTo?: string,
    trackId?: string,
    carId?: string
  ) => {
    const params = new URLSearchParams()
    if (game) params.set('game', game)
    if (driver) params.set('driver', driver)
    if (dateFrom) params.set('date_from', dateFrom)
    if (dateTo) params.set('date_to', dateTo)
    if (trackId) params.set('track_id', trackId)
    if (carId) params.set('car_id', carId)
    const qs = params.toString()
    return req<SessionSummary[]>(qs ? `/api/sessions?${qs}` : '/api/sessions')
  },

  listSessionDrivers: () =>
    req<{ drivers: string[]; has_unassigned: boolean }>('/api/sessions/drivers'),

  listSessionFilters: (game?: string) => {
    const qs = game ? `?game=${encodeURIComponent(game)}` : ''
    return req<SessionFilterOptions>(`/api/sessions/filters${qs}`)
  },

  updateSessionDriver: (sessionId: number, driverLabel: string) =>
    req<SessionSummary>(`/api/sessions/${sessionId}/driver`, {
      method: 'PATCH',
      body: JSON.stringify({ driver_label: driverLabel }),
    }),

  createDemoSession: () =>
    req<SessionSummary>('/api/sessions/demo', { method: 'POST' }),

  deleteSession: (sessionId: number) =>
    req<{ deleted: number }>(`/api/sessions/${sessionId}`, { method: 'DELETE' }),

  listReferenceLaps: () => req<ImportedReferenceLap[]>('/api/reference-laps'),

  promoteLapToReference: (lapId: number, driver_label: string, reference_notes: string) =>
    req<{
      session_id: number
      lap_id: number
      driver_label: string
      reference_notes: string
      track_name: string
      car_model: string
      lap_time_s: number
    }>(`/api/laps/${lapId}/promote-reference`, {
      method: 'POST',
      body: JSON.stringify({ driver_label, reference_notes }),
    }),

  updateReferenceLap: (sessionId: number, driver_label: string, reference_notes: string) =>
    req<ImportedReferenceLap>(`/api/reference-laps/${sessionId}`, {
      method: 'PATCH',
      body: JSON.stringify({ driver_label, reference_notes }),
    }),

  deleteReferenceLap: (sessionId: number) =>
    req<{ deleted: number }>(`/api/reference-laps/${sessionId}`, { method: 'DELETE' }),

  importLap: (payload: Record<string, unknown>) =>
    req<{ session_id: number; lap_id: number; driver_label: string; lap_time_s: number; track_name: string }>(
      '/api/laps/import',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  exportLapUrl: (lapId: number) => `/api/laps/${lapId}/export`,

  getCarGarage: () => req<Record<string, string>>('/api/cars/garage'),

  generateCarImage: (car_model: string, car_id = '', car_class = '', force = false) =>
    req<{ ok: boolean; slug: string; image_url: string | null; model_used: string; cached: boolean; message: string }>(
      '/api/cars/generate',
      {
        method: 'POST',
        body: JSON.stringify({ car_model, car_id, car_class, force }),
      }
    ),

  getRaceState: () => req<RaceStrategyState>('/api/race/state'),

  listRaceTracks: () =>
    req<{ recent: Array<{ track_id: string; track_name: string; length_m: number }>; gt7_catalog: Array<{ track_id: string; track_name: string; length_m: number }> }>('/api/race/tracks'),

  updateRaceConfig: (patch: Partial<RaceConfig> & { pit_stops_completed?: number }) =>
    req<RaceStrategyState>('/api/race/config', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  setPitConfirm: (confirmed: boolean, generate_audio = false) =>
    req<{ alert: RaceAlert; audio_url: string | null; state: RaceStrategyState }>('/api/race/pit-confirm', {
      method: 'POST',
      body: JSON.stringify({ confirmed, generate_audio }),
    }),

  simulateRaceScenario: (scenario: string, generate_audio = false) =>
    req<{ alert: RaceAlert; audio_url: string | null; state: RaceStrategyState }>('/api/race/simulate', {
      method: 'POST',
      body: JSON.stringify({ scenario, generate_audio }),
    }),

  generateTacticalPlans: (focus_note = '', generate_audio = false) =>
    req<TacticalPlanResponse>('/api/race/tactics', {
      method: 'POST',
      body: JSON.stringify({ focus_note, generate_audio }),
    }),

  selectTacticalPlan: (plan_code: string, plan_title = '', generate_audio = false) =>
    req<{ alert: RaceAlert; audio_url: string | null; state: RaceStrategyState }>('/api/race/tactics/select', {
      method: 'POST',
      body: JSON.stringify({ plan_code, plan_title, generate_audio }),
    }),

  listLaps: (sessionId: number) => req<LapSummary[]>(`/api/sessions/${sessionId}/laps`),

  compareLap: (
    lapId: number,
    referenceMode: 'session_best' | 'all_time_best' = 'session_best',
    referenceLapId?: number
  ) => {
    const params = new URLSearchParams({ reference_mode: referenceMode })
    if (referenceLapId) params.set('reference_lap_id', String(referenceLapId))
    return req<LapComparisonResponse>(`/api/laps/${lapId}/compare?${params.toString()}`)
  },

  getDebrief: (
    lapId: number,
    opts: {
      referenceLapId?: number
      referenceMode?: 'session_best' | 'all_time_best'
      forceRefresh?: boolean
      generateAudio?: boolean
      playLocally?: boolean
    } = {}
  ) =>
    req<CoachDebriefResponse>(`/api/laps/${lapId}/debrief`, {
      method: 'POST',
      body: JSON.stringify({
        reference_lap_id: opts.referenceLapId ?? null,
        reference_mode: opts.referenceMode ?? 'session_best',
        force_refresh: opts.forceRefresh ?? false,
        generate_audio: opts.generateAudio ?? false,
        play_locally: opts.playLocally ?? false,
      }),
    }),

  chatWithCoach: (
    lapId: number,
    question: string,
    history: Array<{ role: string; content: string }>,
    referenceLapId?: number
  ) =>
    req<{ answer: string; model_used: string }>('/api/coach/chat', {
      method: 'POST',
      body: JSON.stringify({
        lap_id: lapId,
        reference_lap_id: referenceLapId ?? null,
        question,
        history,
      }),
    }),

  downloadDiagnosticBundle: async (
    opts: { sessionId?: number | null; includeTraces?: boolean } = {}
  ): Promise<string> => {
    const params = new URLSearchParams()
    if (opts.sessionId != null) params.set('session_id', String(opts.sessionId))
    params.set('include_traces', String(opts.includeTraces ?? true))
    const headers: Record<string, string> = {
      'X-App-Language': getCurrentLanguage(),
    }
    const token = getAuthToken()
    if (token) headers.Authorization = `Bearer ${token}`

    const res = await fetch(`/api/diagnostics/bundle?${params.toString()}`, { headers })
    if (!res.ok) {
      const txt = await res.text()
      throw new Error(`${res.status}: ${txt || res.statusText}`)
    }
    const cd = res.headers.get('Content-Disposition') || ''
    const match = cd.match(/filename="?([^"]+)"?/i)
    const filename = match ? match[1] : 'coach-diagnostic.zip'
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    try {
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      a.remove()
    } finally {
      window.setTimeout(() => URL.revokeObjectURL(url), 2000)
    }
    return filename
  },
}

export function formatLapTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) return '—'
  const mins = Math.floor(seconds / 60)
  const rem = seconds - mins * 60
  return `${mins}:${rem.toFixed(3).padStart(6, '0')}`
}

export function formatDelta(delta: number | null | undefined): string {
  if (delta == null || !Number.isFinite(delta)) return '—'
  const sign = delta > 0 ? '+' : ''
  return `${sign}${delta.toFixed(3)}s`
}

export function shortGameBadge(game: string): string {
  const g = game.toLowerCase()
  if (g.includes('competizione') || g === 'acc') return 'ACC'
  if (g.includes('iracing')) return 'iRacing'
  if (g.includes('lemans') || g.includes('lmu')) return 'LMU'
  if (g.includes('gran') || g.includes('gt7')) return 'GT7'
  return game.slice(0, 10)
}

export function makeCarSlug(carModel: string, carId = ''): string {
  const raw = (carModel || carId || 'unknown_car').trim().toLowerCase()
  const slug = raw.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
  return slug || 'unknown_car'
}
