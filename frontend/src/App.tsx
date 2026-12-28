import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  BarChart3,
  Car,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Eye,
  Flag,
  LogIn,
  LogOut,
  Map,
  Palette,
  PanelLeftOpen,
  PanelRightOpen,
  Radio,
  RefreshCw,
  RotateCcw,
  Settings,
  Shield,
  Sparkles,
  Sun,
  User,
  UserPlus,
  UserX,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import pkg from '../package.json'
import { api, formatDelta, formatLapTime, makeCarSlug } from './api'
import { useScreenWakeLock } from './hooks/useScreenWakeLock'
import { CoachPanel } from './components/CoachPanel'
import { CornerTable } from './components/CornerTable'
import { LiveBoard } from './components/LiveBoard'
import { LoginModal } from './components/LoginModal'
import { RaceModeView } from './components/RaceModeView'
import { ReferenceLibraryModal } from './components/ReferenceLibraryModal'
import { SessionSidebar } from './components/SessionSidebar'
import { SettingsModal, type SettingsTab } from './components/SettingsModal'
import { TelemetryCharts } from './components/TelemetryCharts'
import { TrackMap2D } from './components/TrackMap2D'
import type {
  AuthMeResponse,
  CoachDebriefResponse,
  CornerAnalysis,
  ImportedReferenceLap,
  LapComparisonResponse,
  LapSummary,
  LiveStatus,
  RadioBroadcastItem,
  SessionSummary,
  StraightAnalysis,
} from './types'

interface PanelState {
  leftOpen: boolean
  rightOpen: boolean
  liveCollapsed: boolean
  kpiCollapsed: boolean
  trackSectionCollapsed: boolean
  showTrackMap: boolean
  telemetryCollapsed: boolean
}

const DEFAULT_PANELS: PanelState = {
  leftOpen: true,
  rightOpen: true,
  liveCollapsed: true,
  kpiCollapsed: false,
  trackSectionCollapsed: false,
  showTrackMap: true,
  telemetryCollapsed: false,
}

const THEMES = [
  { id: 'carbon-cyan', name: 'Carbon Cyan', swatch: '#22d3ee', bg: '#0d1119' },
  { id: 'scuderia-red', name: 'Scuderia Rosso', swatch: '#ef4444', bg: '#170e10' },
  { id: 'papaya-orange', name: 'Papaya McLaren', swatch: '#f97316', bg: '#15151a' },
  { id: 'racing-green', name: 'British Racing Green', swatch: '#34d399', bg: '#0a1813' },
  { id: 'midnight-purple', name: 'Midnight Telemetry', swatch: '#c084fc', bg: '#120e1f' },
  { id: 'pitwall-light', name: 'Pitwall Light', swatch: '#0284c7', bg: '#f1f5f9' },
] as const

type ThemeId = (typeof THEMES)[number]['id']

function loadTheme(): ThemeId {
  try {
    const saved = localStorage.getItem('simcoach_theme_v1') as ThemeId | null
    if (saved && THEMES.some((t) => t.id === saved)) return saved
  } catch {
    // ignore
  }
  return 'carbon-cyan'
}

function loadPanelState(): PanelState {
  try {
    const raw = localStorage.getItem('simcoach_panels_v2')
    if (raw) return { ...DEFAULT_PANELS, ...JSON.parse(raw) }
  } catch {
    // ignore
  }
  return DEFAULT_PANELS
}

interface SavedUiState {
  appView: 'analysis' | 'race'
  gameFilter: string
  driverFilter: string
  trackFilter: string
  carFilter: string
  dateFrom: string
  dateTo: string
  selectedSessionId: number | null
  selectedLapId: number | null
  referenceLapId: number | null
  referenceMode: 'session_best' | 'all_time_best'
}

function getLocalYmd(offsetDays = 0): string {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function localDayStartIso(ymd: string): string | undefined {
  if (!ymd) return undefined
  const d = new Date(`${ymd}T00:00:00`)
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString()
}

function localDayEndIso(ymd: string): string | undefined {
  if (!ymd) return undefined
  const d = new Date(`${ymd}T23:59:59.999`)
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString()
}

function defaultUiState(): SavedUiState {
  return {
    appView: 'analysis',
    gameFilter: '',
    driverFilter: '',
    trackFilter: '',
    carFilter: '',
    dateFrom: getLocalYmd(-13),
    dateTo: getLocalYmd(0),
    selectedSessionId: null,
    selectedLapId: null,
    referenceLapId: null,
    referenceMode: 'session_best',
  }
}

function loadUiState(): SavedUiState {
  const defaults = defaultUiState()
  try {
    const raw = localStorage.getItem('simcoach_ui_state_v1')
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<SavedUiState>
      return {
        appView: parsed.appView === 'race' ? 'race' : 'analysis',
        gameFilter: typeof parsed.gameFilter === 'string' ? parsed.gameFilter : '',
        driverFilter: typeof parsed.driverFilter === 'string' ? parsed.driverFilter : '',
        trackFilter: typeof parsed.trackFilter === 'string' ? parsed.trackFilter : '',
        carFilter: typeof parsed.carFilter === 'string' ? parsed.carFilter : '',
        dateFrom: typeof parsed.dateFrom === 'string' ? parsed.dateFrom : defaults.dateFrom,
        dateTo: typeof parsed.dateTo === 'string' ? parsed.dateTo : defaults.dateTo,
        selectedSessionId: typeof parsed.selectedSessionId === 'number' ? parsed.selectedSessionId : null,
        selectedLapId: typeof parsed.selectedLapId === 'number' ? parsed.selectedLapId : null,
        referenceLapId: typeof parsed.referenceLapId === 'number' ? parsed.referenceLapId : null,
        referenceMode: parsed.referenceMode === 'all_time_best' ? 'all_time_best' : 'session_best',
      }
    }
  } catch {
    // ignore
  }
  return defaults
}

export default function App() {
  const initialUi = useMemo(() => loadUiState(), [])
  const [live, setLive] = useState<LiveStatus | null>(null)
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [availableDrivers, setAvailableDrivers] = useState<string[]>([])
  const [hasUnassignedDrivers, setHasUnassignedDrivers] = useState(false)
  const [availableTracks, setAvailableTracks] = useState<Array<{ track_id: string; track_name: string; count: number }>>([])
  const [availableCars, setAvailableCars] = useState<Array<{ car_id: string; car_model: string; count: number }>>([])
  const [carGarage, setCarGarage] = useState<Record<string, string>>({})
  const [autoGenCars, setAutoGenCars] = useState(false)
  const [generatingCarSlug, setGeneratingCarSlug] = useState<string | null>(null)
  const [carImgError, setCarImgError] = useState<string | null>(null)
  const [importedReferences, setImportedReferences] = useState<ImportedReferenceLap[]>([])
  const [showRefLibrary, setShowRefLibrary] = useState(false)
  const [promoteLapTarget, setPromoteLapTarget] = useState<{ lap: LapSummary; session: SessionSummary } | null>(null)
  const [simHubSwitchPrompt, setSimHubSwitchPrompt] = useState<{ gameId: string; label: string } | null>(null)
  const [switchingSimHub, setSwitchingSimHub] = useState(false)
  const [gameFilter, setGameFilter] = useState(initialUi.gameFilter)
  const [driverFilter, setDriverFilter] = useState(initialUi.driverFilter)
  const [trackFilter, setTrackFilter] = useState(initialUi.trackFilter)
  const [carFilter, setCarFilter] = useState(initialUi.carFilter)
  const [dateFrom, setDateFrom] = useState(initialUi.dateFrom)
  const [dateTo, setDateTo] = useState(initialUi.dateTo)
  const [selectedSessionId, setSelectedSessionId] = useState<number | null>(initialUi.selectedSessionId)
  const [laps, setLaps] = useState<LapSummary[]>([])
  const [selectedLapId, setSelectedLapId] = useState<number | null>(initialUi.selectedLapId)
  const [referenceLapId, setReferenceLapId] = useState<number | null>(initialUi.referenceLapId)
  const [referenceMode, setReferenceMode] = useState<'session_best' | 'all_time_best'>(initialUi.referenceMode)

  const [comparison, setComparison] = useState<LapComparisonResponse | null>(null)
  const [debrief, setDebrief] = useState<CoachDebriefResponse | null>(null)
  const [loadingDebrief, setLoadingDebrief] = useState(false)
  const [selectedCorner, setSelectedCorner] = useState<CornerAnalysis | null>(null)
  const [selectedStraight, setSelectedStraight] = useState<StraightAnalysis | null>(null)
  const [hoverDistM, setHoverDistM] = useState<number | null>(null)

  const [settingsTab, setSettingsTab] = useState<SettingsTab | null>(null)
  const [panels, setPanels] = useState<PanelState>(loadPanelState)
  const [theme, setTheme] = useState<ThemeId>(loadTheme)
  const [showThemeMenu, setShowThemeMenu] = useState(false)
  const [showDriverMenu, setShowDriverMenu] = useState(false)
  const [newRigDriverName, setNewRigDriverName] = useState('')
  const [autoFollowLive, setAutoFollowLive] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem('simcoach_autofollow_v1')
      return saved === null ? true : saved === '1'
    } catch {
      return true
    }
  })
  const [browserAudioEnabled, setBrowserAudioEnabled] = useState<boolean>(() => {
    try {
      return localStorage.getItem('simcoach_browser_audio_v1') === '1'
    } catch {
      return false
    }
  })
  const [appView, setAppView] = useState<'analysis' | 'race'>(initialUi.appView)
  const wakeLock = useScreenWakeLock()
  const [auth, setAuth] = useState<AuthMeResponse | null>(null)
  const [showLoginModal, setShowLoginModal] = useState(false)
  const [wheelToast, setWheelToast] = useState<{ kind: string; message: string } | null>(null)
  const lastWheelEventIdRef = useRef<number | null>(null)
  const lastLiveLapIdRef = useRef<number | null>(null)
  const lastDebriefLapIdRef = useRef<number | null>(null)
  const lastRadioSeqRef = useRef<number | null>(null)
  const radioQueueRef = useRef<RadioBroadcastItem[]>([])
  const playingRadioRef = useRef<RadioBroadcastItem | null>(null)
  const liveRadioAudioRef = useRef<HTMLAudioElement>(null)
  const wheelToastTimerRef = useRef<number | null>(null)

  const handleWheelEvent = useCallback(
    (eventId: number, kind: string, message: string, radioMuted?: boolean) => {
      if (!eventId) return
      // First observation on page load: sync silently without replaying old toast
      if (lastWheelEventIdRef.current === null) {
        lastWheelEventIdRef.current = eventId
        return
      }
      if (eventId <= lastWheelEventIdRef.current) return
      lastWheelEventIdRef.current = eventId

      if (typeof radioMuted === 'boolean') {
        setLive((prev) => (prev ? { ...prev, radio_muted_by_wheel: radioMuted } : prev))
      }
      if (message) {
        setWheelToast({ kind, message })
        if (wheelToastTimerRef.current !== null) {
          window.clearTimeout(wheelToastTimerRef.current)
        }
        wheelToastTimerRef.current = window.setTimeout(() => {
          setWheelToast(null)
        }, 4500)
      }
    },
    []
  )

  const canEdit = auth ? auth.can_edit : true
  const isLocked = Boolean(auth && auth.role === 'anonymous')
  const activeRigDriver =
    (typeof live?.active_rig_driver === 'string' ? live.active_rig_driver : auth?.active_rig_driver) || ''
  const activeDriverUsername =
    activeRigDriver || (auth && auth.auth_enabled && auth.authenticated && auth.role === 'driver' ? auth.username : '')

  // Persist active view, filters & selected session/lap so mode switches & reloads keep state
  useEffect(() => {
    try {
      const payload: SavedUiState = {
        appView,
        gameFilter,
        driverFilter,
        trackFilter,
        carFilter,
        dateFrom,
        dateTo,
        selectedSessionId,
        selectedLapId,
        referenceLapId,
        referenceMode,
      }
      localStorage.setItem('simcoach_ui_state_v1', JSON.stringify(payload))
    } catch {
      // ignore
    }
  }, [appView, gameFilter, driverFilter, trackFilter, carFilter, dateFrom, dateTo, selectedSessionId, selectedLapId, referenceLapId, referenceMode])

  const refreshAuth = useCallback(async () => {
    try {
      const me = await api.authMe()
      setAuth(me)
      return me
    } catch {
      return null
    }
  }, [])

  useEffect(() => {
    refreshAuth()
  }, [refreshAuth])

  const switchAppView = async (view: 'analysis' | 'race') => {
    setAppView(view)
    if (!canEdit) return
    try {
      // Explicit practice vs race sync so Analyse ALWAYS delivers Coaching Pit Radio (never stuck in race mode!)
      await api.updateRaceConfig({ mode: view === 'race' ? 'race' : 'practice' })
    } catch {
      // ignore if backend restarting
    }
  }

  // Keep backend radio mode aligned with the restored UI view on load
  useEffect(() => {
    if (!auth || !canEdit) return
    api.updateRaceConfig({ mode: appView === 'race' ? 'race' : 'practice' }).catch(() => {})
  }, [auth, canEdit, appView])

  const toggleBrowserAudio = () => {
    const next = !browserAudioEnabled
    setBrowserAudioEnabled(next)
    try {
      localStorage.setItem('simcoach_browser_audio_v1', next ? '1' : '0')
    } catch {
      // ignore
    }
    // Unlock HTML5 Audio autoplay policy on user gesture
    if (next && liveRadioAudioRef.current) {
      liveRadioAudioRef.current.muted = false
      if (live?.last_radio_audio_url) {
        liveRadioAudioRef.current.src = live.last_radio_audio_url
        liveRadioAudioRef.current.play().catch(() => {})
      }
    }
  }

  const playNextQueuedRadio = useCallback(() => {
    const el = liveRadioAudioRef.current
    if (!el) {
      playingRadioRef.current = null
      return
    }
    if (radioQueueRef.current.length === 0) {
      playingRadioRef.current = null
      return
    }
    // Highest priority first (lowest priority number), FIFO within same priority
    radioQueueRef.current.sort((a, b) => a.priority - b.priority || a.seq - b.seq)
    const next = radioQueueRef.current.shift()!
    playingRadioRef.current = next
    el.src = next.audio_url
    el.currentTime = 0
    el.play().catch(() => {
      playingRadioRef.current = null
    })
  }, [])

  // Priority Browser Pit-Radio Queue (never swallows rapid bursts or cuts off mid-sentence; P1 interrupts P3/P4!)
  useEffect(() => {
    const broadcasts = live?.recent_radio_broadcasts ?? []
    const latestSeq = live?.last_radio_seq ?? 0
    if (lastRadioSeqRef.current === null) {
      lastRadioSeqRef.current = latestSeq
      return
    }
    if (!latestSeq || latestSeq <= lastRadioSeqRef.current) return

    const unseen = broadcasts.filter((b) => b.seq > (lastRadioSeqRef.current ?? 0) && b.audio_url)
    lastRadioSeqRef.current = latestSeq

    if (!browserAudioEnabled || unseen.length === 0) return

    let shouldInterrupt = false
    for (const item of unseen) {
      // Deduplicate queued same-kind items (keep freshest)
      radioQueueRef.current = radioQueueRef.current.filter((q) => !item.kind || q.kind !== item.kind)
      radioQueueRef.current.push(item)
      if (item.priority === 1 && playingRadioRef.current && playingRadioRef.current.priority >= 3) {
        shouldInterrupt = true
      }
    }
    // Cap browser queue to 6 items
    if (radioQueueRef.current.length > 6) {
      radioQueueRef.current.sort((a, b) => a.priority - b.priority || a.seq - b.seq)
      radioQueueRef.current = radioQueueRef.current.slice(0, 6)
    }

    if (shouldInterrupt && liveRadioAudioRef.current) {
      liveRadioAudioRef.current.pause()
      playingRadioRef.current = null
    }
    if (!playingRadioRef.current) {
      playNextQueuedRadio()
    }
  }, [live?.last_radio_seq, live?.recent_radio_broadcasts, browserAudioEnabled, playNextQueuedRadio])

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      localStorage.setItem('simcoach_theme_v1', theme)
    } catch {
      // ignore
    }
  }, [theme])

  const togglePanel = (key: keyof PanelState) => {
    setPanels((prev) => {
      const next = { ...prev, [key]: !prev[key] }
      try {
        localStorage.setItem('simcoach_panels_v2', JSON.stringify(next))
      } catch {
        // ignore
      }
      return next
    })
  }

  // Poll live SimHub status every 1s (picks up instant wheel commands in both Analyse & Race Mode)
  useEffect(() => {
    if (isLocked) return
    let active = true
    const poll = async () => {
      try {
        const s = await api.getLiveStatus()
        if (active) {
          setLive(s)
          if (s.wheel_event_id) {
            handleWheelEvent(
              s.wheel_event_id,
              s.wheel_event_kind || '',
              s.wheel_event_message || '',
              s.radio_muted_by_wheel
            )
          } else if (lastWheelEventIdRef.current === null) {
            lastWheelEventIdRef.current = 0
          }
        }
      } catch {
        // Backend starting or unauthorized
      }
    }
    poll()
    const timer = setInterval(poll, 1000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [isLocked, handleWheelEvent])

  const loadSessionsAndRefs = useCallback(async () => {
    if (isLocked) return
    const [list, filterMeta, refs, garage, aiCfg] = await Promise.all([
      api.listSessions(
        gameFilter || undefined,
        driverFilter || undefined,
        localDayStartIso(dateFrom),
        localDayEndIso(dateTo),
        trackFilter || undefined,
        carFilter || undefined
      ),
      api.listSessionFilters(gameFilter || undefined).catch(() => ({
        drivers: [],
        has_unassigned: false,
        tracks: [],
        cars: [],
      })),
      api.listReferenceLaps(),
      api.getCarGarage(),
      canEdit ? api.getAISettings().catch(() => null) : Promise.resolve(null),
    ])
    setSessions(list)
    setAvailableDrivers(filterMeta.drivers)
    setHasUnassignedDrivers(filterMeta.has_unassigned)
    setAvailableTracks(filterMeta.tracks)
    setAvailableCars(filterMeta.cars)
    if (trackFilter && !filterMeta.tracks.some((t) => t.track_id.toLowerCase() === trackFilter.toLowerCase())) {
      setTrackFilter('')
    }
    if (carFilter && !filterMeta.cars.some((c) => c.car_id.toLowerCase() === carFilter.toLowerCase())) {
      setCarFilter('')
    }
    setImportedReferences(refs)
    setCarGarage(garage)
    if (aiCfg) setAutoGenCars(aiCfg.auto_generate_car_images)
    if (list.length > 0 && (!selectedSessionId || !list.some((s) => s.id === selectedSessionId))) {
      setSelectedSessionId(list[0].id)
    } else if (list.length === 0) {
      setSelectedSessionId(null)
    }
  }, [gameFilter, driverFilter, dateFrom, dateTo, selectedSessionId, isLocked, canEdit])

  useEffect(() => {
    loadSessionsAndRefs()
  }, [loadSessionsAndRefs])

  useEffect(() => {
    if (!selectedSessionId) {
      setLaps([])
      setSelectedLapId(null)
      return
    }
    let cancelled = false
    api.listLaps(selectedSessionId).then((list) => {
      if (cancelled) return
      setLaps(list)
      if (list.length > 0) {
        // Preserve currently selected lap if it belongs to this session (survives reloads & mode switches)
        setSelectedLapId((prev) => (prev && list.some((l) => l.id === prev) ? prev : list[list.length - 1].id))
      } else {
        setSelectedLapId(null)
      }
    })
    return () => {
      cancelled = true
    }
  }, [selectedSessionId])

  const fetchDebrief = useCallback(
    async (
      lapId: number,
      opts: { forceRefresh?: boolean; generateAudio?: boolean } = {}
    ) => {
      setLoadingDebrief(true)
      try {
        const d = await api.getDebrief(lapId, {
          referenceLapId: referenceLapId ?? undefined,
          referenceMode,
          forceRefresh: opts.forceRefresh,
          generateAudio: opts.generateAudio,
        })
        setDebrief(d)
      } finally {
        setLoadingDebrief(false)
      }
    },
    [referenceLapId, referenceMode]
  )

  useEffect(() => {
    if (!selectedLapId) {
      setComparison(null)
      setDebrief(null)
      return
    }
    let cancelled = false
    setSelectedCorner(null)
    api.compareLap(selectedLapId, referenceMode, referenceLapId ?? undefined).then((comp) => {
      if (cancelled) return
      setComparison(comp)
      fetchDebrief(selectedLapId)
    })
    return () => {
      cancelled = true
    }
  }, [selectedLapId, referenceMode, referenceLapId, fetchDebrief])

  const focusCornerIndices = useMemo(
    () => new Set((comparison?.top_focus_corners ?? []).map((c) => c.corner_index)),
    [comparison]
  )

  const handleToggleRadio = async () => {
    if (!live) return
    const res = await api.toggleRadio(!live.radio_enabled)
    setLive({ ...live, radio_enabled: res.radio_enabled })
  }

  const handleCreateDemo = async () => {
    const s = await api.createDemoSession()
    await loadSessionsAndRefs()
    setSelectedSessionId(s.id)
  }

  const handleDeleteSession = async (sessionId: number) => {
    await api.deleteSession(sessionId)
    if (selectedSessionId === sessionId) {
      setSelectedSessionId(null)
      setComparison(null)
      setDebrief(null)
    }
    await loadSessionsAndRefs()
  }

  const handleAssignSessionDriver = async (sessionId: number, driverLabel: string) => {
    await api.updateSessionDriver(sessionId, driverLabel)
    await loadSessionsAndRefs()
  }

  const handleSelectRigDriver = async (name: string) => {
    const updated = await api.setActiveRigDriver(name)
    setAuth(updated)
    setLive((prev) => (prev ? { ...prev, active_rig_driver: updated.active_rig_driver } : prev))
    setShowDriverMenu(false)
  }

  const handleAddRigDriver = async (e: React.FormEvent) => {
    e.preventDefault()
    const clean = newRigDriverName.trim()
    if (!clean) return
    const updated = await api.setActiveRigDriver(clean)
    setAuth(updated)
    setLive((prev) => (prev ? { ...prev, active_rig_driver: updated.active_rig_driver } : prev))
    setNewRigDriverName('')
    setShowDriverMenu(false)
  }

  const handleRemoveRigDriver = async (name: string) => {
    const updated = await api.removeRigDriver(name)
    setAuth(updated)
    setLive((prev) => (prev ? { ...prev, active_rig_driver: updated.active_rig_driver } : prev))
  }

  const handleImportedLap = async (importedLapId: number) => {
    await loadSessionsAndRefs()
    setReferenceLapId(importedLapId)
  }

  const handleSettingsSaved = async () => {
    const me = await refreshAuth()
    const [s, aiCfg] = await Promise.all([
      api.getLiveStatus().catch(() => null),
      me?.can_edit !== false ? api.getAISettings().catch(() => null) : Promise.resolve(null),
    ])
    if (s) setLive(s)
    if (aiCfg) setAutoGenCars(aiCfg.auto_generate_car_images)
    if (selectedLapId) {
      await fetchDebrief(selectedLapId, { forceRefresh: true })
    }
  }

  const handleAuthChanged = async () => {
    await refreshAuth()
    await loadSessionsAndRefs()
    const s = await api.getLiveStatus().catch(() => null)
    if (s) setLive(s)
  }

  const handleLogout = async () => {
    await api.authLogout()
    setSettingsTab(null)
    await handleAuthChanged()
  }

  const handleGenerateCarImage = useCallback(
    async (carModel: string, carId: string, carClass: string, force = false) => {
      const slug = makeCarSlug(carModel, carId)
      if (generatingCarSlug === slug) return
      setGeneratingCarSlug(slug)
      setCarImgError(null)
      try {
        const res = await api.generateCarImage(carModel, carId, carClass, force)
        if (res.ok && res.image_url) {
          setCarGarage((prev) => ({ ...prev, [res.slug]: res.image_url! }))
        } else {
          setCarImgError(res.message)
        }
      } catch (err) {
        setCarImgError(err instanceof Error ? err.message : String(err))
      } finally {
        setGeneratingCarSlug(null)
      }
    },
    [generatingCarSlug]
  )

  // Optional auto-generation of missing car images (strictly 1x per unique car when enabled)
  useEffect(() => {
    if (!canEdit || !autoGenCars || !comparison || !live?.gemini_configured) return
    const { car_model, car_id, car_class } = comparison.session
    const slug = makeCarSlug(car_model, car_id)
    if (!carGarage[slug] && generatingCarSlug !== slug) {
      handleGenerateCarImage(car_model, car_id, car_class, false)
    }
  }, [canEdit, autoGenCars, comparison, live?.gemini_configured, carGarage, generatingCarSlug, handleGenerateCarImage])

  useEffect(() => {
    try {
      localStorage.setItem('simcoach_autofollow_v1', autoFollowLive ? '1' : '0')
    } catch {
      // ignore
    }
  }, [autoFollowLive])

  // Auto-refresh sessions, laps & jump to newest completed lap live while driving!
  useEffect(() => {
    const newLapId = live?.latest_lap_id ?? null
    const newSessId = live?.latest_session_id ?? null
    if (!newLapId) {
      if (lastLiveLapIdRef.current === null) lastLiveLapIdRef.current = 0
      return
    }
    if (lastLiveLapIdRef.current === null) {
      lastLiveLapIdRef.current = newLapId
      return
    }
    if (newLapId <= lastLiveLapIdRef.current) return
    lastLiveLapIdRef.current = newLapId

    void (async () => {
      await loadSessionsAndRefs()
      if (autoFollowLive && newSessId) {
        if (selectedSessionId !== newSessId) {
          setSelectedSessionId(newSessId)
          setReferenceLapId(null)
        } else {
          const freshLaps = await api.listLaps(newSessId)
          setLaps(freshLaps)
        }
        setSelectedLapId(newLapId)
      } else if (selectedSessionId && newSessId === selectedSessionId) {
        const freshLaps = await api.listLaps(selectedSessionId)
        setLaps(freshLaps)
      }
    })()
  }, [live?.latest_lap_id, live?.latest_session_id, autoFollowLive, selectedSessionId, loadSessionsAndRefs])

  // Auto-refresh Coach Panel when background post-lap Gemini debrief + audio finishes
  useEffect(() => {
    const readyLapId = live?.latest_debrief_lap_id ?? null
    if (!readyLapId) {
      if (lastDebriefLapIdRef.current === null) lastDebriefLapIdRef.current = 0
      return
    }
    if (lastDebriefLapIdRef.current === null) {
      lastDebriefLapIdRef.current = readyLapId
      return
    }
    if (readyLapId <= lastDebriefLapIdRef.current) return
    lastDebriefLapIdRef.current = readyLapId

    if (selectedLapId === readyLapId) {
      void fetchDebrief(readyLapId)
    }
  }, [live?.latest_debrief_lap_id, selectedLapId, fetchDebrief])

  const isSelfCheck = Boolean(comparison && comparison.lap.id === comparison.reference_lap.id)
  const activeCarSlug = comparison ? makeCarSlug(comparison.session.car_model, comparison.session.car_id) : ''
  const activeCarImgUrl = activeCarSlug ? carGarage[activeCarSlug] : undefined

  const currentLapIdx = useMemo(
    () => (selectedLapId ? laps.findIndex((l) => l.id === selectedLapId) : -1),
    [laps, selectedLapId]
  )
  const canPrevLap = currentLapIdx > 0
  const canNextLap = currentLapIdx >= 0 && currentLapIdx < laps.length - 1

  const stepLap = useCallback(
    (delta: -1 | 1) => {
      if (currentLapIdx < 0) return
      const nextIdx = currentLapIdx + delta
      if (nextIdx >= 0 && nextIdx < laps.length) {
        setSelectedLapId(laps[nextIdx].id)
      }
    },
    [currentLapIdx, laps]
  )

  // Left / Right arrow keys step through laps when not typing in an input
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.key === 'ArrowLeft') {
        stepLap(-1)
      } else if (e.key === 'ArrowRight') {
        stepLap(1)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [stepLap])

  return (
    <div className="h-screen w-screen flex flex-col bg-carbon-950 text-slate-100 overflow-hidden">
      {/* Top Bar */}
      <header className="h-12 shrink-0 border-b border-carbon-700 bg-carbon-900 px-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-2 shrink-0">
            <img src="/favicon.svg" alt="AI Racing Coach Logo" className="w-6 h-6 rounded" />
            <h1 className="text-sm font-bold tracking-tight text-slate-100">
              AI Racing Sim Coach
            </h1>
            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-carbon-800 text-slate-400 border border-carbon-700">
              v{pkg.version}
            </span>
          </div>

          {/* Primary Mode Switcher: Analysis & Coaching vs. Pitwall Race Mode */}
          <div className="inline-flex items-center rounded-lg bg-carbon-950 border border-carbon-700 p-0.5 shrink-0">
            <button
              onClick={() => switchAppView('analysis')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                appView === 'analysis'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <BarChart3 className="w-3.5 h-3.5" />
              Analyse
            </button>
            <button
              onClick={() => switchAppView('race')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                appView === 'race'
                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <Flag className="w-3.5 h-3.5" />
              Rennmodus
            </button>
          </div>

          <button
            onClick={() => canEdit && setSettingsTab('simhub')}
            disabled={!canEdit}
            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border transition truncate ${
              live?.simhub_connected
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/25'
                : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
            } ${!canEdit ? 'cursor-default' : ''}`}
            title={canEdit ? 'Klicken für SimHub Plugin-Diagnose' : 'Live SimHub-Status'}
          >
            <Activity className="w-3 h-3 shrink-0" />
            {live?.simhub_connected
              ? `SimHub Live (${live.packets_per_sec} Hz) • ${live.game} • ${live.speed_kmh} km/h`
              : live?.plugin_installed
                ? 'SimHub Plugin bereit (warte auf Fahrt)'
                : 'SimHub Plugin nicht installiert'}
          </button>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {/* Active Rig / Endurance Stint Driver Switcher (1-browser multi-driver & multi-browser safe!) */}
          <div className="relative">
            <button
              type="button"
              onClick={() => canEdit && setShowDriverMenu((v) => !v)}
              disabled={!canEdit}
              title={
                canEdit
                  ? 'Aktiven Fahrer am Lenkrad wechseln (Langstrecken-Stint / Fahrerwechsel ohne Abmelden)'
                  : 'Aktueller Fahrer am Lenkrad'
              }
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-semibold border transition ${
                activeRigDriver
                  ? 'bg-cyan-500/15 text-cyan-200 border-cyan-500/40 hover:bg-cyan-500/25'
                  : 'bg-amber-500/10 text-amber-300 border-amber-500/35 hover:bg-amber-500/20'
              } ${!canEdit ? 'cursor-default' : ''}`}
            >
              {activeRigDriver ? <User className="w-3.5 h-3.5" /> : <UserX className="w-3.5 h-3.5" />}
              <span className="max-w-[130px] truncate">
                {activeRigDriver ? `Am Lenkrad: ${activeRigDriver}` : 'Nicht angemeldet'}
              </span>
              {canEdit && <ChevronDown className="w-3 h-3 opacity-70" />}
            </button>

            {showDriverMenu && canEdit && (
              <div
                className="absolute right-0 mt-1.5 w-64 rounded-lg bg-carbon-900 border border-carbon-600 shadow-2xl p-2 z-40 space-y-2"
                onMouseLeave={() => setShowDriverMenu(false)}
              >
                <div className="px-1.5 pb-1.5 border-b border-carbon-700">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                    Am Lenkrad (Stint-Fahrer)
                  </div>
                  <div className="text-[10px] text-slate-400 mt-0.5 leading-snug">
                    1-Klick Fahrerwechsel für Langstrecke – startet automatisch eine neue Session unter dem gewählten Fahrer.
                  </div>
                </div>

                <div className="space-y-1 max-h-44 overflow-y-auto">
                  {(auth?.rig_drivers ?? []).map((drv) => {
                    const isActive = activeRigDriver.toLowerCase() === drv.toLowerCase()
                    const isAccount = (auth?.users ?? []).some(
                      (u) => u.username.toLowerCase() === drv.toLowerCase()
                    )
                    return (
                      <div key={drv} className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleSelectRigDriver(drv)}
                          className={`flex-1 flex items-center justify-between px-2 py-1.5 rounded text-xs transition ${
                            isActive
                              ? 'bg-cyan-500/20 text-cyan-200 font-bold border border-cyan-500/40'
                              : 'text-slate-200 hover:bg-carbon-800 border border-transparent'
                          }`}
                        >
                          <span className="flex items-center gap-1.5 truncate">
                            <User className="w-3.5 h-3.5 shrink-0 text-cyan-400" />
                            <span className="truncate">{drv}</span>
                          </span>
                          {isActive && <span className="text-[10px] text-cyan-300">AKTIV</span>}
                        </button>
                        {!isAccount && (
                          <button
                            type="button"
                            onClick={() => handleRemoveRigDriver(drv)}
                            title={`${drv} aus Team-Liste entfernen`}
                            className="p-1 text-slate-500 hover:text-rose-400 rounded"
                          >
                            <X className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    )
                  })}

                  <button
                    type="button"
                    onClick={() => handleSelectRigDriver('')}
                    className={`w-full flex items-center justify-between px-2 py-1.5 rounded text-xs transition ${
                      !activeRigDriver
                        ? 'bg-amber-500/15 text-amber-200 font-semibold border border-amber-500/40'
                        : 'text-slate-400 hover:bg-carbon-800 border border-transparent'
                    }`}
                  >
                    <span className="flex items-center gap-1.5">
                      <UserX className="w-3.5 h-3.5 shrink-0" />
                      Nicht angemeldet (Ohne Fahrer)
                    </span>
                    {!activeRigDriver && <span className="text-[10px]">AKTIV</span>}
                  </button>
                </div>

                <form onSubmit={handleAddRigDriver} className="flex gap-1 pt-1.5 border-t border-carbon-700">
                  <input
                    type="text"
                    value={newRigDriverName}
                    onChange={(e) => setNewRigDriverName(e.target.value)}
                    placeholder="Neuer Fahrer (z. B. Alex)"
                    className="flex-1 min-w-0 bg-carbon-950 border border-carbon-700 rounded px-2 py-1 text-xs text-slate-100 focus:outline-none focus:border-cyan-400"
                  />
                  <button
                    type="submit"
                    disabled={!newRigDriverName.trim()}
                    title="Fahrer hinzufügen & aktivieren"
                    className="px-2 py-1 rounded bg-cyan-500 text-carbon-950 hover:bg-cyan-400 disabled:opacity-40 transition"
                  >
                    <UserPlus className="w-3.5 h-3.5" />
                  </button>
                </form>
              </div>
            )}
          </div>

          {/* Theme Switcher */}
          <div className="relative">
            <button
              onClick={() => setShowThemeMenu((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium border transition ${
                showThemeMenu
                  ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400/50'
                  : 'bg-carbon-800 text-slate-300 border-carbon-700 hover:text-slate-100'
              }`}
              title="Farbdesign wählen"
            >
              <Palette className="w-3.5 h-3.5" />
              Design
            </button>
            {showThemeMenu && (
              <div
                className="absolute right-0 mt-1.5 w-52 rounded-lg bg-carbon-900 border border-carbon-600 shadow-2xl p-1.5 z-40 space-y-0.5"
                onMouseLeave={() => setShowThemeMenu(false)}
              >
                <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 border-b border-carbon-700">
                  Farbdesign
                </div>
                {THEMES.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => {
                      setTheme(t.id)
                      setShowThemeMenu(false)
                    }}
                    className={`w-full flex items-center justify-between px-2 py-1.5 rounded text-xs transition ${
                      theme === t.id
                        ? 'bg-cyan-500/20 text-cyan-300 font-semibold'
                        : 'text-slate-300 hover:bg-carbon-800'
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <span
                        className="w-3.5 h-3.5 rounded-full border border-white/20 shrink-0"
                        style={{ background: `linear-gradient(135deg, ${t.bg} 45%, ${t.swatch} 55%)` }}
                      />
                      {t.name}
                    </span>
                    {theme === t.id && <span className="text-[10px]">✓</span>}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Screen Wake Lock Toggle (keeps tablet/laptop display awake even over LAN HTTP!) */}
          <button
            type="button"
            onClick={wakeLock.toggle}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium border transition ${
              wakeLock.enabled
                ? wakeLock.active
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/40 hover:bg-amber-500/25'
                  : 'bg-amber-500/10 text-amber-200/80 border-amber-500/30 hover:bg-amber-500/20'
                : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
            }`}
            title={
              wakeLock.enabled
                ? wakeLock.mode === 'native'
                  ? 'Bildschirm bleibt an (Native Wake Lock aktiv)'
                  : wakeLock.mode === 'video'
                    ? 'Bildschirm bleibt an (LAN-Fallback aktiv)'
                    : 'Bildschirm-Wachhalter bereit (aktiviert sich beim ersten Klick/Tippen)'
                : 'Verhindern, dass der Bildschirm während der Session ausgeht'
            }
          >
            <Sun className="w-3.5 h-3.5" />
            Wach: {wakeLock.enabled ? 'EIN' : 'AUS'}
          </button>

          {/* Browser Live Audio Auto-Play Toggle (ideal for LAN tablets/laptops & headsets) */}
          <button
            type="button"
            onClick={toggleBrowserAudio}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium border transition ${
              browserAudioEnabled
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/25'
                : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
            }`}
            title="Spielt neuen Boxenfunk sofort automatisch in diesem Browser ab (auch auf Zweitgeräten im LAN)"
          >
            {browserAudioEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            Browser-Ton: {browserAudioEnabled ? 'EIN' : 'AUS'}
          </button>

          {/* Post-Lap Pit Radio Toggle (Driver only) */}
          {canEdit && (
            <button
              onClick={handleToggleRadio}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium border transition ${
                live?.radio_enabled && !live?.radio_muted_by_wheel
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/40 hover:bg-amber-500/25'
                  : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
              }`}
              title="Boxenfunk automatisch nach jeder abgeschlossenen Runde"
            >
              {live?.radio_enabled && !live?.radio_muted_by_wheel ? (
                <Radio className="w-3.5 h-3.5" />
              ) : (
                <VolumeX className="w-3.5 h-3.5" />
              )}
              Boxenfunk:{' '}
              {live?.radio_muted_by_wheel ? 'LENKRAD MUTE' : live?.radio_enabled ? 'EIN' : 'AUS'}
            </button>
          )}

          {/* Full AI, Pit Radio & Access Settings Button (Driver only) */}
          {canEdit && (
            <button
              onClick={() => setSettingsTab('llm')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium border transition ${
                live?.gemini_configured
                  ? 'bg-violet-500/15 text-violet-300 border-violet-500/40 hover:bg-violet-500/25'
                  : 'bg-rose-500/15 text-rose-300 border-rose-500/40 hover:bg-rose-500/25'
              }`}
            >
              <Settings className="w-3.5 h-3.5" />
              {live?.gemini_configured
                ? `KI & Funk (${live.active_voice || 'OK'})`
                : 'KI & Funk einrichten'}
            </button>
          )}

          {/* Spectator / Driver Role Badge & Login/Logout */}
          {auth?.auth_enabled && (
            auth.authenticated ? (
              <div className="inline-flex items-center gap-1.5">
                <span
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-semibold border ${
                    auth.role === 'driver'
                      ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                      : 'bg-carbon-800 text-slate-300 border-carbon-600'
                  }`}
                >
                  {auth.role === 'driver' ? (
                    <Shield className="w-3 h-3" />
                  ) : (
                    <Eye className="w-3 h-3" />
                  )}
                  {auth.role === 'driver' ? `Fahrer: ${auth.username}` : `Beobachter: ${auth.username}`}
                </span>
                <button
                  onClick={handleLogout}
                  title="Abmelden"
                  className="inline-flex items-center gap-1 px-2 py-1 rounded text-xs bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-rose-300 hover:border-rose-500/40 transition"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <div className="inline-flex items-center gap-1.5">
                <span className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-semibold bg-amber-500/10 text-amber-300 border border-amber-500/30">
                  <Eye className="w-3 h-3" />
                  Beobachter (Nur Lesen)
                </span>
                <button
                  onClick={() => setShowLoginModal(true)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 hover:bg-cyan-500/30 transition"
                >
                  <LogIn className="w-3.5 h-3.5" />
                  Anmelden
                </button>
              </div>
            )
          )}
        </div>
      </header>

      {/* Main Content: Either Pitwall Race Mode or 3-Column Telemetry Analysis */}
      {appView === 'race' ? (
        <div className="flex-1 overflow-y-auto">
          <RaceModeView
            geminiConfigured={Boolean(live?.gemini_configured)}
            canEdit={canEdit}
            activeRigDriver={activeRigDriver}
          />
        </div>
      ) : (
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Sliding Drawer / Collapsed Edge Rail */}
        <div
          className={`shrink-0 h-full overflow-hidden transition-all duration-200 ease-out flex ${
            panels.leftOpen ? 'w-80' : 'w-8'
          }`}
        >
          {panels.leftOpen ? (
            <SessionSidebar
              sessions={sessions}
              carGarage={carGarage}
              canEdit={canEdit}
              selectedSessionId={selectedSessionId}
              laps={laps}
              importedReferences={importedReferences}
              selectedLapId={selectedLapId}
              referenceLapId={referenceLapId}
              referenceMode={referenceMode}
              gameFilter={gameFilter}
              driverFilter={driverFilter}
              trackFilter={trackFilter}
              carFilter={carFilter}
              dateFrom={dateFrom}
              dateTo={dateTo}
              availableDrivers={availableDrivers}
              hasUnassignedDrivers={hasUnassignedDrivers}
              availableTracks={availableTracks}
              availableCars={availableCars}
              activeDriverUsername={activeDriverUsername}
              onGameFilterChange={(nextGame) => {
                setGameFilter(nextGame)
                setTrackFilter('')
                setCarFilter('')
                if (nextGame && canEdit && (live?.plugin_installed || live?.simhub_connected)) {
                  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '')
                  const curNorm = norm(live?.game || '')
                  const nextNorm = norm(nextGame)
                  if (curNorm !== nextNorm) {
                    const labels: Record<string, string> = {
                      AssettoCorsaCompetizione: 'Assetto Corsa Competizione (ACC)',
                      IRacing: 'iRacing',
                      LMU: 'Le Mans Ultimate (LMU)',
                      GranTurismo7: 'Gran Turismo 7 (GT7)',
                    }
                    setSimHubSwitchPrompt({
                      gameId: nextGame,
                      label: labels[nextGame] || nextGame,
                    })
                  }
                }
              }}
              onDriverFilterChange={setDriverFilter}
              onTrackFilterChange={setTrackFilter}
              onCarFilterChange={setCarFilter}
              onDateRangeChange={(from, to) => {
                setDateFrom(from)
                setDateTo(to)
              }}
              onSelectSession={(sid) => {
                setSelectedSessionId(sid)
                setReferenceLapId(null)
              }}
              onAssignSessionDriver={handleAssignSessionDriver}
              onDeleteSession={handleDeleteSession}
              onSelectLap={setSelectedLapId}
              onSelectReferenceLap={setReferenceLapId}
              onReferenceModeChange={setReferenceMode}
              onOpenReferenceLibrary={() => {
                setPromoteLapTarget(null)
                setShowRefLibrary(true)
              }}
              onPromoteLapToReference={(lap) => {
                const sess = sessions.find((s) => s.id === lap.session_id) || comparison?.session || null
                if (sess) {
                  setPromoteLapTarget({ lap, session: sess })
                  setShowRefLibrary(true)
                }
              }}
              onCreateDemo={handleCreateDemo}
              onImportedLap={handleImportedLap}
              onCollapse={() => togglePanel('leftOpen')}
            />
          ) : (
            <button
              onClick={() => togglePanel('leftOpen')}
              title="Sessions & Runden ausschieben"
              className="w-8 h-full border-r border-carbon-700 bg-carbon-900 hover:bg-carbon-800 flex flex-col items-center pt-3 gap-3 text-slate-400 hover:text-cyan-300 transition"
            >
              <PanelLeftOpen className="w-4 h-4 shrink-0" />
              <span
                className="text-[10px] font-bold tracking-widest uppercase"
                style={{ writingMode: 'vertical-rl', transform: 'rotate(180deg)' }}
              >
                Sessions
              </span>
            </button>
          )}
        </div>

        {/* Center Telemetry Area — every panel has its own inline fold button */}
        <main className="flex-1 overflow-y-auto p-3 space-y-3 min-w-0">
          <LiveBoard
            collapsed={panels.liveCollapsed}
            onToggleCollapse={() => togglePanel('liveCollapsed')}
            onWheelEvent={handleWheelEvent}
          />

          {!comparison ? (
            <div className="h-64 flex items-center justify-center text-sm text-slate-500">
              Wähle links eine Session und Runde aus, um die Telemetrie zu analysieren.
            </div>
          ) : (
            <>
              {/* Inline Collapsible KPI Strip with Built-in Lap Stepper */}
              <div className="bg-carbon-900 border border-carbon-700 rounded-lg px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <button
                      type="button"
                      onClick={() => togglePanel('kpiCollapsed')}
                      className="text-xs font-semibold text-slate-200 hover:text-cyan-300 transition shrink-0"
                    >
                      Runden-Überblick
                    </button>

                    {/* Compact Lap Stepper (works even when left sidebar is collapsed!) */}
                    {laps.length > 0 && (
                      <div className="inline-flex items-center gap-1 bg-carbon-950 border border-carbon-700 rounded-md px-1 py-0.5">
                        <button
                          type="button"
                          onClick={() => stepLap(-1)}
                          disabled={!canPrevLap}
                          title="Vorherige Runde (Pfeiltaste links)"
                          className="p-0.5 rounded text-slate-300 hover:text-cyan-300 hover:bg-carbon-800 disabled:opacity-30 transition"
                        >
                          <ChevronLeft className="w-3.5 h-3.5" />
                        </button>
                        <select
                          value={selectedLapId ?? ''}
                          onChange={(e) => setSelectedLapId(Number(e.target.value))}
                          className="bg-transparent text-xs font-mono tabular-nums text-cyan-300 focus:outline-none cursor-pointer px-1"
                          title="Runde direkt wählen"
                        >
                          {laps.map((l) => {
                            const isPb =
                              l.delta_to_best_s !== null && Math.abs(l.delta_to_best_s) < 0.001 && l.is_valid
                            return (
                              <option key={l.id} value={l.id} className="bg-carbon-900 text-slate-100">
                                Runde #{l.lap_number} — {formatLapTime(l.lap_time_s)}{' '}
                                {isPb ? '(PB)' : `(${formatDelta(l.delta_to_best_s)})`}
                              </option>
                            )
                          })}
                        </select>
                        <button
                          type="button"
                          onClick={() => stepLap(1)}
                          disabled={!canNextLap}
                          title="Nächste Runde (Pfeiltaste rechts)"
                          className="p-0.5 rounded text-slate-300 hover:text-cyan-300 hover:bg-carbon-800 disabled:opacity-30 transition"
                        >
                          <ChevronRight className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}

                    <span
                      className={`text-xs font-mono tabular-nums font-semibold ${
                        comparison.total_delta_s > 0.05
                          ? 'text-rose-400'
                          : comparison.total_delta_s < -0.05
                            ? 'text-emerald-400'
                            : 'text-slate-300'
                      }`}
                    >
                      {formatDelta(comparison.total_delta_s)}
                    </span>

                    {comparison.session.driver_label ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-cyan-500/10 text-cyan-300 border border-cyan-500/30">
                        <User className="w-3 h-3" />
                        {comparison.session.driver_label}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-amber-500/10 text-amber-300 border border-amber-500/30">
                        <UserX className="w-3 h-3" />
                        Nicht angemeldet
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setAutoFollowLive((v) => !v)}
                      title="Springt nach jeder abgeschlossenen Live-Runde automatisch auf die neue Runde"
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold border transition ${
                        autoFollowLive
                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/25'
                          : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                      }`}
                    >
                      <Activity className="w-3 h-3" />
                      Live-Follow: {autoFollowLive ? 'AN' : 'AUS'}
                    </button>
                    <button
                      type="button"
                      onClick={() => togglePanel('kpiCollapsed')}
                      title={panels.kpiCollapsed ? 'Überblick aufklappen' : 'Überblick einklappen'}
                      className="p-0.5 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
                    >
                      {panels.kpiCollapsed ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronUp className="w-4 h-4" />
                      )}
                    </button>
                  </div>
                </div>

                {!panels.kpiCollapsed && (
                  <div className="grid grid-cols-1 xl:grid-cols-5 gap-2.5 mt-2">
                    {/* Showroom Car Card (locally cached per car model) */}
                    <div className="relative bg-carbon-950 border border-carbon-800 rounded-lg overflow-hidden min-h-[96px] group flex flex-col justify-end">
                      {activeCarImgUrl ? (
                        <>
                          <img
                            src={activeCarImgUrl}
                            alt={comparison.session.car_model}
                            className="absolute inset-0 w-full h-full object-cover"
                          />
                          <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/20 to-transparent" />
                          {canEdit && (
                            <button
                              type="button"
                              disabled={generatingCarSlug === activeCarSlug}
                              onClick={() =>
                                handleGenerateCarImage(
                                  comparison.session.car_model,
                                  comparison.session.car_id,
                                  comparison.session.car_class,
                                  true
                                )
                              }
                              title="Showroom-Bild neu generieren"
                              className="absolute top-1.5 right-1.5 p-1 rounded bg-black/60 text-slate-200 hover:text-cyan-300 opacity-0 group-hover:opacity-100 transition disabled:opacity-50"
                            >
                              <RefreshCw
                                className={`w-3.5 h-3.5 ${
                                  generatingCarSlug === activeCarSlug ? 'animate-spin' : ''
                                }`}
                              />
                            </button>
                          )}
                          <div className="relative z-10 px-2.5 py-1.5">
                            <div className="text-[11px] font-bold text-white truncate drop-shadow">
                              {comparison.session.car_model}
                            </div>
                            {comparison.session.car_class && (
                              <div className="text-[9px] uppercase tracking-wider text-cyan-300 font-semibold">
                                {comparison.session.car_class}
                              </div>
                            )}
                          </div>
                        </>
                      ) : (
                        <div className="p-2.5 flex flex-col items-center justify-center text-center h-full gap-1.5">
                          <Car className="w-5 h-5 text-slate-500" />
                          <div className="text-[11px] font-semibold text-slate-200 truncate max-w-full">
                            {comparison.session.car_model}
                          </div>
                          {canEdit && (
                            <button
                              type="button"
                              disabled={generatingCarSlug === activeCarSlug || !live?.gemini_configured}
                              onClick={() =>
                                handleGenerateCarImage(
                                  comparison.session.car_model,
                                  comparison.session.car_id,
                                  comparison.session.car_class,
                                  false
                                )
                              }
                              title={
                                live?.gemini_configured
                                  ? 'Einmalig ein Showroom-Bild für dieses Auto erzeugen'
                                  : 'Bitte zuerst Gemini API-Key eintragen'
                              }
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 hover:bg-cyan-500/30 disabled:opacity-40 transition"
                            >
                              <Sparkles className="w-3 h-3" />
                              {generatingCarSlug === activeCarSlug ? 'Generiere...' : 'Auto-Bild'}
                            </button>
                          )}
                          {carImgError && (
                            <span className="text-[9px] text-rose-400 truncate max-w-full" title={carImgError}>
                              {carImgError}
                            </span>
                          )}
                        </div>
                      )}
                    </div>

                    <div className="bg-carbon-950/70 border border-carbon-800 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        Gewählte Runde #{comparison.lap.lap_number}
                      </div>
                      <div className="text-xl font-bold font-mono tabular-nums text-cyan-300 mt-0.5">
                        {formatLapTime(comparison.lap.lap_time_s)}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {comparison.session.track_name}
                      </div>
                    </div>

                    <div className="bg-carbon-950/70 border border-carbon-800 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        {isSelfCheck
                          ? 'PB-Selbstcheck (Technik-Modus)'
                          : `Referenz Runde #${comparison.reference_lap.lap_number}`}
                      </div>
                      <div className="text-xl font-bold font-mono tabular-nums text-amber-300 mt-0.5">
                        {formatLapTime(comparison.reference_lap.lap_time_s)}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {isSelfCheck
                          ? 'Prüft absolutes Coasting, Trail-Braking & ABS/TC'
                          : comparison.session.car_model}
                      </div>
                    </div>

                    <div className="bg-carbon-950/70 border border-carbon-800 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        Gesamt-Delta
                      </div>
                      <div
                        className={`text-xl font-bold font-mono tabular-nums mt-0.5 ${
                          comparison.total_delta_s > 0.05
                            ? 'text-rose-400'
                            : comparison.total_delta_s < -0.05
                              ? 'text-emerald-400'
                              : 'text-slate-200'
                        }`}
                      >
                        {formatDelta(comparison.total_delta_s)}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        Vmax {comparison.lap.max_speed_kmh.toFixed(0)} km/h
                      </div>
                    </div>

                    <div className="bg-carbon-950/70 border border-rose-500/30 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-rose-300">
                        {isSelfCheck ? 'Technik-Potenzial' : 'Top Hebel (Klick zum Zoomen)'}
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {comparison.top_focus_corners.map((c) => (
                          <button
                            key={c.corner_index}
                            onClick={() =>
                              setSelectedCorner(
                                selectedCorner?.corner_index === c.corner_index ? null : c
                              )
                            }
                            className={`px-2 py-0.5 rounded text-xs font-medium border transition ${
                              selectedCorner?.corner_index === c.corner_index
                                ? 'bg-cyan-500/25 text-cyan-200 border-cyan-400'
                                : 'bg-rose-500/15 text-rose-200 border-rose-500/40 hover:bg-rose-500/25'
                            }`}
                          >
                            {c.name}{' '}
                            {!isSelfCheck && `(${c.time_loss_s > 0 ? '+' : ''}${c.time_loss_s.toFixed(2)}s)`}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {/* Sector Splits (S1 / S2 / S3) + Theoretical Best Lap + Incident Detection Banner */}
                {!panels.kpiCollapsed && (comparison.sector_summary || comparison.lap.incident_tag) && (
                  <div className="mt-2 pt-2 border-t border-carbon-800 flex flex-wrap items-center justify-between gap-2">
                    {comparison.sector_summary && (
                      <div className="flex flex-wrap items-center gap-2 font-mono tabular-nums">
                        <span className="text-[10px] font-sans uppercase tracking-wider text-slate-400">
                          Sektoren
                        </span>
                        {comparison.sector_summary.sectors.map((sec) => {
                          const badgeCls =
                            sec.status === 'purple'
                              ? 'bg-fuchsia-500/20 border-fuchsia-500/50 text-fuchsia-200'
                              : sec.status === 'green'
                                ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                                : sec.status === 'yellow'
                                  ? 'bg-amber-500/15 border-amber-500/40 text-amber-200'
                                  : 'bg-carbon-950 border-carbon-700 text-slate-300'
                          return (
                            <div
                              key={sec.sector}
                              title={
                                sec.best_s !== null
                                  ? `Sektor ${sec.sector} • Session-Best: ${sec.best_s.toFixed(3)}s${
                                      sec.ref_s !== null ? ` • Ref: ${sec.ref_s.toFixed(3)}s` : ''
                                    }`
                                  : `Sektor ${sec.sector}`
                              }
                              className={`px-2 py-0.5 rounded border text-xs flex items-center gap-1.5 ${badgeCls}`}
                            >
                              <span className="text-[10px] font-bold opacity-80">S{sec.sector}</span>
                              <span className="font-bold">
                                {sec.lap_s !== null ? `${sec.lap_s.toFixed(3)}s` : '—'}
                              </span>
                              {!isSelfCheck && sec.delta_to_ref_s !== null && (
                                <span
                                  className={`text-[10px] ${
                                    sec.delta_to_ref_s < -0.02
                                      ? 'text-emerald-300'
                                      : sec.delta_to_ref_s > 0.02
                                        ? 'text-rose-300'
                                        : 'text-slate-400'
                                  }`}
                                >
                                  ({sec.delta_to_ref_s > 0 ? '+' : ''}
                                  {sec.delta_to_ref_s.toFixed(2)}s)
                                </span>
                              )}
                            </div>
                          )
                        })}

                        {comparison.sector_summary.theoretical_best_s !== null && (
                          <div className="px-2 py-0.5 rounded border border-fuchsia-500/30 bg-fuchsia-500/10 text-xs text-fuchsia-200 flex items-center gap-1.5">
                            <span className="text-[10px] font-sans uppercase text-fuchsia-300/90">
                              Theor. Best
                            </span>
                            <span className="font-bold">
                              {formatLapTime(comparison.sector_summary.theoretical_best_s)}
                            </span>
                            {comparison.sector_summary.theoretical_gain_s !== null &&
                              comparison.sector_summary.theoretical_gain_s >= 0.01 && (
                                <span className="text-[10px] text-emerald-300">
                                  (−{comparison.sector_summary.theoretical_gain_s.toFixed(2)}s Potenzial)
                                </span>
                              )}
                          </div>
                        )}

                        <span className="text-[10px] font-sans text-slate-500">
                          {comparison.sector_summary.sectors_source === 'trace'
                            ? '2m-Trace Sektoren'
                            : 'Sim-Sektoren'}
                        </span>
                      </div>
                    )}

                    {comparison.lap.incident_tag && (
                      <div className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-200 border border-amber-500/40">
                        {comparison.lap.incident_detail || `Vorfall erkannt: ${comparison.lap.incident_tag}`}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Combined Track Map + Corner Analysis Panel (fold together, toggle Map separately) */}
              <div className="bg-carbon-900 border border-carbon-700 rounded-lg px-3 py-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => togglePanel('trackSectionCollapsed')}
                      className="text-xs font-semibold text-slate-200 hover:text-cyan-300 transition"
                    >
                      Strecke, Kurven ({comparison.corners.length}) &amp; Geraden ({comparison.straights?.length ?? 0})
                    </button>
                    {(selectedCorner || selectedStraight) && (
                      <button
                        onClick={() => {
                          setSelectedCorner(null)
                          setSelectedStraight(null)
                        }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 hover:bg-cyan-500/30 transition"
                      >
                        <RotateCcw className="w-3 h-3" />
                        {selectedCorner ? selectedCorner.name : selectedStraight?.name} (Reset)
                      </button>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {!panels.trackSectionCollapsed && (
                      <button
                        type="button"
                        onClick={() => togglePanel('showTrackMap')}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium border transition ${
                          panels.showTrackMap
                            ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40 hover:bg-cyan-500/25'
                            : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                        }`}
                        title="2D-Streckenkarte separat ein- oder ausblenden"
                      >
                        <Map className="w-3 h-3" />
                        {panels.showTrackMap ? 'Karte: AN' : 'Karte: AUS'}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => togglePanel('trackSectionCollapsed')}
                      title={
                        panels.trackSectionCollapsed
                          ? 'Strecke & Kurven-Analyse aufklappen'
                          : 'Strecke & Kurven-Analyse komplett einklappen'
                      }
                      className="p-0.5 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
                    >
                      {panels.trackSectionCollapsed ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronUp className="w-4 h-4" />
                      )}
                    </button>
                  </div>
                </div>

                {!panels.trackSectionCollapsed && (
                  <div className="grid grid-cols-1 xl:grid-cols-12 gap-2.5 mt-2 items-stretch">
                    {panels.showTrackMap && (
                      <div className="xl:col-span-4">
                        <TrackMap2D
                          traces={comparison.traces}
                          corners={comparison.corners}
                          selectedCornerIndex={selectedCorner?.corner_index ?? null}
                          hoverDistM={hoverDistM}
                          onSelectCorner={setSelectedCorner}
                        />
                      </div>
                    )}
                    <div className={panels.showTrackMap ? 'xl:col-span-8' : 'xl:col-span-12'}>
                      <CornerTable
                        corners={comparison.corners}
                        straights={comparison.straights ?? []}
                        focusCornerIndices={focusCornerIndices}
                        selectedCornerIndex={selectedCorner?.corner_index ?? null}
                        selectedStraightIndex={selectedStraight?.straight_index ?? null}
                        onSelectCorner={(c) => {
                          setSelectedStraight(null)
                          setSelectedCorner(c)
                        }}
                        onSelectStraight={(st) => {
                          setSelectedCorner(null)
                          setSelectedStraight(st)
                        }}
                      />
                    </div>
                  </div>
                )}
              </div>

              {/* Synchronized Telemetry Charts (directly foldable on its own header) */}
              <TelemetryCharts
                traces={comparison.traces}
                selectedCorner={selectedCorner}
                selectedStraight={selectedStraight}
                lapLabel={`Runde #${comparison.lap.lap_number}`}
                refLabel={`Ref #${comparison.reference_lap.lap_number}`}
                collapsed={panels.telemetryCollapsed}
                onToggleCollapse={() => togglePanel('telemetryCollapsed')}
                onHoverDist={setHoverDistM}
              />
            </>
          )}
        </main>

        {/* Right Sliding Drawer / Collapsed Edge Rail */}
        {comparison && (
          <div
            className={`shrink-0 h-full overflow-hidden transition-all duration-200 ease-out flex ${
              panels.rightOpen ? 'w-96' : 'w-8'
            }`}
          >
            {panels.rightOpen ? (
              <CoachPanel
                comparison={comparison}
                debrief={debrief}
                loadingDebrief={loadingDebrief}
                geminiConfigured={Boolean(live?.gemini_configured)}
                canEdit={canEdit}
                onRefreshDebrief={(opts) => fetchDebrief(comparison.lap.id, opts)}
                onCollapse={() => togglePanel('rightOpen')}
              />
            ) : (
              <button
                onClick={() => togglePanel('rightOpen')}
                title="KI-Renningenieur ausschieben"
                className="w-8 h-full border-l border-carbon-700 bg-carbon-900 hover:bg-carbon-800 flex flex-col items-center pt-3 gap-3 text-slate-400 hover:text-violet-300 transition"
              >
                <PanelRightOpen className="w-4 h-4 shrink-0" />
                <span
                  className="text-[10px] font-bold tracking-widest uppercase"
                  style={{ writingMode: 'vertical-rl' }}
                >
                  KI-Coach
                </span>
              </button>
            )}
          </div>
        )}
      </div>
      )}

      {/* Full AI, Pit Radio, SimHub & Access Settings Modal */}
      {settingsTab && canEdit && (
        <SettingsModal
          initialTab={settingsTab}
          live={live}
          onClose={() => setSettingsTab(null)}
          onSaved={handleSettingsSaved}
        />
      )}

      {/* Reference Library Modal (Promote PB, Import, Edit Tyre/LW/Tuning Notes, Delete) */}
      {showRefLibrary && (
        <ReferenceLibraryModal
          references={importedReferences}
          activeSession={sessions.find((s) => s.id === selectedSessionId) || comparison?.session || null}
          activeReferenceLapId={referenceLapId}
          promoteTarget={promoteLapTarget}
          canEdit={canEdit}
          onClose={() => {
            setShowRefLibrary(false)
            setPromoteLapTarget(null)
          }}
          onSelectReference={(lapId) => setReferenceLapId(lapId)}
          onChanged={async (selectLapId) => {
            await loadSessionsAndRefs()
            if (selectLapId) setReferenceLapId(selectLapId)
          }}
          onClearPromoteTarget={() => setPromoteLapTarget(null)}
        />
      )}

      {/* Login Modal (mandatory lock-screen when public spectator is off, or on-demand) */}
      {(isLocked || showLoginModal) && (
        <LoginModal
          mandatory={isLocked}
          onClose={isLocked ? undefined : () => setShowLoginModal(false)}
          onLoggedIn={handleAuthChanged}
        />
      )}

      {/* Confirmation Modal: Also switch active game in SimHub? */}
      {simHubSwitchPrompt && canEdit && (
        <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-carbon-900 border border-carbon-700 rounded-xl w-full max-w-md p-4 shadow-2xl space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-100">
                <Radio className="w-4 h-4 text-cyan-400" />
                Spiel auch in SimHub wechseln?
              </div>
              <button
                type="button"
                onClick={() => setSimHubSwitchPrompt(null)}
                className="p-1 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-slate-300 leading-relaxed">
              Du hast den Filter auf <strong className="text-cyan-300">{simHubSwitchPrompt.label}</strong> umgestellt
              {live?.game ? (
                <>
                  {' '}
                  (in SimHub ist aktuell <strong className="text-slate-100">{live.game}</strong> aktiv).
                </>
              ) : (
                '.'
              )}{' '}
              Möchtest du das Spiel auch in <strong>SimHub</strong> umschalten?
            </p>

            {(live?.speed_kmh ?? 0) > 5 && (
              <div className="px-3 py-2 rounded-lg bg-amber-500/15 border border-amber-500/40 text-[11px] text-amber-200">
                Achtung: Dein Fahrzeug bewegt sich gerade ({(live?.speed_kmh ?? 0).toFixed(0)} km/h). Ein Wechsel trennt die laufende Telemetrie!
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={switchingSimHub}
                onClick={() => setSimHubSwitchPrompt(null)}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-slate-100 transition"
              >
                Nein, nur Filter
              </button>
              <button
                type="button"
                disabled={switchingSimHub}
                onClick={async () => {
                  setSwitchingSimHub(true)
                  try {
                    const res = await api.switchSimHubGame(
                      simHubSwitchPrompt.gameId,
                      (live?.speed_kmh ?? 0) > 5
                    )
                    setSimHubSwitchPrompt(null)
                    setWheelToast({ kind: 'simhub_switch', message: res.message })
                    window.setTimeout(() => setWheelToast(null), 4000)
                  } catch (err) {
                    setSimHubSwitchPrompt(null)
                    setWheelToast({
                      kind: 'simhub_switch_err',
                      message: `SimHub-Wechsel fehlgeschlagen: ${err instanceof Error ? err.message : String(err)}`,
                    })
                    window.setTimeout(() => setWheelToast(null), 5000)
                  } finally {
                    setSwitchingSimHub(false)
                  }
                }}
                className="px-3 py-1.5 rounded-lg text-xs font-bold bg-cyan-500 text-black hover:bg-cyan-400 disabled:opacity-50 transition"
              >
                {switchingSimHub ? 'Wechsle...' : 'Ja, in SimHub wechseln'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Instant Steering-Wheel Command Toast Feedback */}
      {wheelToast && (
        <div className="fixed bottom-4 right-4 z-50 max-w-sm bg-carbon-900/95 border border-cyan-400/60 shadow-2xl rounded-xl px-4 py-3 flex items-center gap-3 backdrop-blur">
          <div
            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
              wheelToast.kind === 'confirm_pit_stop' || wheelToast.kind === 'pit_exit_reset'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : wheelToast.kind === 'request_strategy_update'
                  ? 'bg-violet-500/20 text-violet-300 border border-violet-500/40'
                  : 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
            }`}
          >
            {wheelToast.kind === 'confirm_pit_stop' || wheelToast.kind === 'pit_exit_reset' ? (
              <Flag className="w-4 h-4" />
            ) : wheelToast.kind === 'request_strategy_update' ? (
              <Sparkles className="w-4 h-4" />
            ) : live?.radio_muted_by_wheel ? (
              <VolumeX className="w-4 h-4" />
            ) : (
              <Radio className="w-4 h-4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[10px] uppercase tracking-wider font-bold text-cyan-300">
              SimHub Lenkrad-Befehl
            </div>
            <div className="text-xs font-semibold text-slate-100 mt-0.5">
              {wheelToast.message}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setWheelToast(null)}
            className="text-slate-400 hover:text-slate-200 p-1 shrink-0"
            title="Schließen"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {/* Hidden Live Browser Pit-Radio Audio Player (Priority Queue) */}
      <audio
        ref={liveRadioAudioRef}
        className="hidden"
        onEnded={() => window.setTimeout(playNextQueuedRadio, 220)}
        onError={() => {
          playingRadioRef.current = null
          window.setTimeout(playNextQueuedRadio, 150)
        }}
      />
    </div>
  )
}
