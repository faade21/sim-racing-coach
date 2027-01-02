import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  BarChart3,
  Bot,
  Car,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  Eye,
  Flag,
  Gamepad2,
  Globe,
  Info,
  LayoutDashboard,
  LayoutGrid,
  List,
  LogIn,
  LogOut,
  Map,
  Menu,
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
import { api, formatDelta, formatLapTime, makeCarSlug, resolveAuthorizedMediaUrl } from './api'
import { useI18n, type Language } from './i18n'
import { useScreenWakeLock } from './hooks/useScreenWakeLock'
import { AuthImg } from './components/AuthMedia'
import { CoachPanel } from './components/CoachPanel'
import { ButtonBoardView } from './components/ButtonBoardView'
import { CornerTable } from './components/CornerTable'
import { GameSwitcherModal } from './components/GameSwitcherModal'
import { SetupWizardModal } from './components/SetupWizardModal'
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

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>
}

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
  { id: 'pure-black', name: 'Pure Black', swatch: '#22d3ee', bg: '#000000' },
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
  const { lang, setLang, tr } = useI18n()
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
  const [showGameSwitcher, setShowGameSwitcher] = useState(false)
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
  const [showQuickMenu, setShowQuickMenu] = useState(false)
  const [showDriverMenu, setShowDriverMenu] = useState(false)
  const [newRigDriverName, setNewRigDriverName] = useState('')
  const [viewportTier, setViewportTier] = useState<'mobile' | 'tablet' | 'desktop'>(() => {
    if (typeof window === 'undefined') return 'desktop'
    if (window.innerWidth < 768) return 'mobile'
    if (window.innerWidth < 1280) return 'tablet'
    return 'desktop'
  })
  const [mobileAnalysisTab, setMobileAnalysisTab] = useState<'sessions' | 'overview' | 'telemetry' | 'coach'>('overview')
  const [tabletDrawer, setTabletDrawer] = useState<'left' | 'right' | null>(null)
  const [pwaPrompt, setPwaPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [pwaStandalone, setPwaStandalone] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      Boolean((window.navigator as Navigator & { standalone?: boolean }).standalone)
    )
  })
  const [pwaSwReady, setPwaSwReady] = useState<boolean>(false)

  useEffect(() => {
    const onBeforeInstall = (e: Event) => {
      e.preventDefault()
      setPwaPrompt(e as BeforeInstallPromptEvent)
    }
    const onAppInstalled = () => {
      setPwaPrompt(null)
      setPwaStandalone(true)
    }
    window.addEventListener('beforeinstallprompt', onBeforeInstall)
    window.addEventListener('appinstalled', onAppInstalled)

    if ('serviceWorker' in navigator && window.isSecureContext) {
      navigator.serviceWorker.ready
        .then(() => setPwaSwReady(true))
        .catch(() => setPwaSwReady(false))
    }

    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstall)
      window.removeEventListener('appinstalled', onAppInstalled)
    }
  }, [])

  const handleInstallPwa = async () => {
    if (!pwaPrompt) return
    try {
      await pwaPrompt.prompt()
      const choice = await pwaPrompt.userChoice
      if (choice.outcome === 'accepted') {
        setPwaPrompt(null)
        setShowQuickMenu(false)
      }
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    const updateTier = () => {
      const w = window.innerWidth
      setViewportTier(w < 768 ? 'mobile' : w < 1280 ? 'tablet' : 'desktop')
    }
    window.addEventListener('resize', updateTier)
    return () => window.removeEventListener('resize', updateTier)
  }, [])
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
  const [showButtonBoard, setShowButtonBoard] = useState<boolean>(() => {
    try {
      const p = new URLSearchParams(window.location.search).get('view')
      return p === 'board' || p === 'buttonboard'
    } catch {
      return false
    }
  })
  const wakeLock = useScreenWakeLock()
  const [auth, setAuth] = useState<AuthMeResponse | null>(null)
  const [showLoginModal, setShowLoginModal] = useState(false)
  const [showSetupWizard, setShowSetupWizard] = useState(false)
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
  const showFirstRunWizard = Boolean(auth?.setup_required || showSetupWizard)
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

  const openButtonBoard = () => {
    setShowQuickMenu(false)
    setShowButtonBoard(true)
  }

  const closeButtonBoard = () => {
    setShowButtonBoard(false)
    try {
      const url = new URL(window.location.href)
      if (url.searchParams.has('view')) {
        url.searchParams.delete('view')
        window.history.replaceState({}, '', url.pathname + url.search + url.hash)
      }
    } catch {
      // ignore
    }
  }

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
    // Unlock HTML5 Audio autoplay policy on user gesture using a tiny silent WAV (never replay old radio)
    if (next && liveRadioAudioRef.current) {
      const el = liveRadioAudioRef.current
      el.muted = false
      if (!playingRadioRef.current) {
        el.src = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA'
        el.play().catch(() => {})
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
    resolveAuthorizedMediaUrl(next.audio_url).then((src) => {
      if (!src || playingRadioRef.current !== next) {
        if (playingRadioRef.current === next) playingRadioRef.current = null
        return
      }
      el.src = src
      el.currentTime = 0
      el.play().catch(() => {
        playingRadioRef.current = null
      })
    })
  }, [])

  // Priority Browser Pit-Radio Queue (never swallows rapid bursts or cuts off mid-sentence; P1 interrupts P3/P4!)
  const hasLiveStatus = live !== null
  useEffect(() => {
    if (!hasLiveStatus) return
    const broadcasts = live?.recent_radio_broadcasts ?? []
    const latestSeq = live?.last_radio_seq ?? 0
    if (lastRadioSeqRef.current === null) {
      // Seed watermark from first real backend status so reload never replays historical broadcasts
      lastRadioSeqRef.current = latestSeq
      return
    }
    // Backend restarted and sequence reset to 0/1
    if (latestSeq < lastRadioSeqRef.current) {
      lastRadioSeqRef.current = 0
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
  }, [hasLiveStatus, live?.last_radio_seq, live?.recent_radio_broadcasts, browserAudioEnabled, playNextQueuedRadio])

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
  }, [gameFilter, driverFilter, trackFilter, carFilter, dateFrom, dateTo, selectedSessionId, isLocked, canEdit])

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
  }, [selectedLapId, referenceMode, referenceLapId, fetchDebrief, lang])

  const focusCornerIndices = useMemo(
    () => new Set((comparison?.top_focus_corners ?? []).map((c) => c.corner_index)),
    [comparison]
  )

  const handleSwitchLanguage = useCallback(
    async (next: Language) => {
      setLang(next)
      if (canEdit) {
        try {
          await api.updateAISettings({ language: next })
        } catch {
          // ignore offline/spectator errors
        }
      }
    },
    [setLang, canEdit]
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
    const trimmedModel = (car_model || '').trim()
    // Never auto-generate random showroom images for unresolved numeric GT7 car IDs (e.g. "3657")
    if (
      !trimmedModel ||
      /^\d+$/.test(trimmedModel) ||
      /^(unknown|unknown[_ ]?car|gt7[_ -]?car[_ -]?\d+|n\/a)$/i.test(trimmedModel)
    ) {
      return
    }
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

function formatSimHubGame(raw: string): { full: string; short: string } {
  const k = (raw || '').toLowerCase().replace(/[^a-z0-9]/g, '')
  if (!k) return { full: '', short: '' }
  if (k === 'acc' || k.includes('competizione')) return { full: 'ACC', short: 'ACC' }
  if (k === 'iracing') return { full: 'iRacing', short: 'iRacing' }
  if (k === 'lmu' || k.includes('lemans')) return { full: 'Le Mans Ultimate', short: 'LMU' }
  if (k === 'gt7' || k.includes('granturismo7')) return { full: 'Gran Turismo 7', short: 'GT7' }
  return { full: raw, short: raw.slice(0, 10) }
}

function formatDriverInitials(name: string, allDrivers: string[] = []): string {
  const clean = (name || '').trim()
  if (!clean) return '—'
  const baseFor = (n: string): string => {
    const parts = n.trim().split(/[\s._-]+/).filter(Boolean)
    if (parts.length >= 2) {
      return (parts[0][0] + parts[1][0]).toUpperCase()
    }
    return n.replace(/[^a-zA-Z0-9ÄÖÜäöüß]/g, '').slice(0, 2).toUpperCase() || n.slice(0, 2).toUpperCase()
  }
  const base = baseFor(clean)
  const lowerClean = clean.toLowerCase()
  const hasCollision = allDrivers.some(
    (other) => other.trim().toLowerCase() !== lowerClean && baseFor(other) === base
  )
  if (!hasCollision) return base
  const alnum = clean.replace(/[^a-zA-Z0-9ÄÖÜäöüß]/g, '').toUpperCase()
  return alnum.slice(0, 3) || base
}

  const isMobile = viewportTier === 'mobile'
  const isTablet = viewportTier === 'tablet'
  const isDesktop = viewportTier === 'desktop'

  const renderSessionSidebar = (opts: { fullWidth?: boolean; onCollapse?: () => void; closeOnPick?: boolean } = {}) => (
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
        // Pure session-history filter (never switches SimHub automatically!)
        setGameFilter(nextGame)
        setTrackFilter('')
        setCarFilter('')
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
        if (referenceLapId !== null) {
          const activeLibRef = importedReferences.find((r) => r.lap_id === referenceLapId)
          const nextSess = sessions.find((s) => s.id === sid)
          if (activeLibRef && nextSess) {
            const trackMatches =
              (activeLibRef.track_id
                ? activeLibRef.track_id.toLowerCase() === (nextSess.track_id || '').toLowerCase()
                : false) ||
              (activeLibRef.track_name
                ? activeLibRef.track_name.toLowerCase() === (nextSess.track_name || '').toLowerCase()
                : false)
            const carMatches =
              (activeLibRef.car_id
                ? activeLibRef.car_id.toLowerCase() === (nextSess.car_id || '').toLowerCase()
                : false) ||
              (activeLibRef.car_model
                ? activeLibRef.car_model.toLowerCase() === (nextSess.car_model || '').toLowerCase()
                : false)
            if (!trackMatches || !carMatches) {
              setReferenceLapId(null)
              setReferenceMode('session_best')
              const msg = tr(
                `Referenzrunde automatisch entladen — passt nicht zu ${nextSess.track_name || nextSess.track_id} / ${nextSess.car_model} (zurück auf Session PB).`,
                `Reference lap unloaded automatically — does not match ${nextSess.track_name || nextSess.track_id} / ${nextSess.car_model} (reverted to Session PB).`
              )
              setWheelToast({ kind: 'ref_unloaded', message: msg })
              if (wheelToastTimerRef.current !== null) {
                window.clearTimeout(wheelToastTimerRef.current)
              }
              wheelToastTimerRef.current = window.setTimeout(() => setWheelToast(null), 5000)
            }
          } else {
            setReferenceLapId(null)
          }
        }
      }}
      onAssignSessionDriver={handleAssignSessionDriver}
      onDeleteSession={handleDeleteSession}
      onSelectLap={(lid) => {
        setSelectedLapId(lid)
        if (opts.closeOnPick) {
          setTabletDrawer(null)
          if (isMobile) setMobileAnalysisTab('overview')
        }
      }}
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
      onCollapse={opts.onCollapse}
      fullWidth={opts.fullWidth}
    />
  )

  const gt7DirectReady = Boolean(live?.gt7_native_enabled)
  const gt7DirectLive = Boolean(live?.gt7_native_connected)
  const simhubReady = Boolean(
    live &&
      (live.simhub_connected ||
        gt7DirectLive ||
        gt7DirectReady ||
        (live.plugin_installed && live.simhub_running))
  )
  const activeSimHubGameRaw =
    live?.simhub_active_game ||
    (live?.simhub_connected && live?.game
      ? live.game
      : gt7DirectLive
        ? 'GranTurismo7'
        : gt7DirectReady && !live?.simhub_running
          ? 'GranTurismo7'
          : '')
  const activeSimHubGameLabel = formatSimHubGame(activeSimHubGameRaw)
  const showingGt7Direct = Boolean(
    gt7DirectLive && activeSimHubGameRaw.toLowerCase().includes('turismo')
  )
  const appBuildNumber = (import.meta.env.VITE_BUILD_NUMBER || '').trim()
  const appGitSha = (import.meta.env.VITE_GIT_SHA || '').trim().slice(0, 7)
  const appBuildTime = (import.meta.env.VITE_BUILD_TIME || '').trim()
  const versionBadgeLabel = appBuildNumber
    ? `v${pkg.version} · #${appBuildNumber}`
    : `v${pkg.version} · dev`
  const versionBuildTooltip = [
    `v${pkg.version}`,
    appBuildNumber ? `Build #${appBuildNumber}` : 'Local Dev Build',
    appGitSha ? `Commit ${appGitSha}` : '',
    appBuildTime ? appBuildTime.replace('T', ' ').replace('Z', ' UTC') : '',
  ]
    .filter(Boolean)
    .join(' • ')
  const versionSubline = [
    appGitSha ? `Commit ${appGitSha}` : '',
    appBuildTime ? appBuildTime.slice(0, 10) : '',
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <div className="h-[100dvh] w-screen flex flex-col bg-carbon-950 text-slate-100 overflow-hidden">
      {showButtonBoard ? (
        <ButtonBoardView
          canEdit={canEdit}
          activeSimGame={activeSimHubGameRaw}
          radioEnabled={Boolean(live?.radio_enabled)}
          radioMutedByWheel={Boolean(live?.radio_muted_by_wheel)}
          onToggleRadio={handleToggleRadio}
          onCloseBoard={closeButtonBoard}
        />
      ) : (
        <>
      {/* Top Bar — Clean, collision-free across Smartphone, Tablet & Desktop */}
      <header className="min-h-[54px] shrink-0 border-b border-carbon-700 bg-carbon-900 px-2 sm:px-4 py-1.5 flex items-center justify-between gap-1.5 sm:gap-2 z-30">
        {/* Left: Brand + Primary Mode Switcher + Compact Live Indicator */}
        <div className="flex items-center gap-1.5 sm:gap-3 min-w-0">
          <div className="flex items-center gap-2 shrink-0">
            <img src="/icons/icon-192.png" alt="AI Racing Coach Logo" className="w-7 h-7 sm:w-8 sm:h-8 rounded-md" />
            <h1 className="hidden xl:block text-sm font-bold tracking-tight text-slate-100 whitespace-nowrap">
              AI Racing Sim Coach
            </h1>
            <span
              title={versionBuildTooltip}
              className="hidden 2xl:inline-block px-1.5 py-0.5 rounded text-[10px] font-mono bg-carbon-950 text-slate-400 border border-carbon-800 whitespace-nowrap"
            >
              {versionBadgeLabel}
            </span>
          </div>

          {/* Primary Mode Switcher: ALWAYS 1-tap visible on every screen size */}
          <div className="inline-flex items-center h-10 rounded-lg bg-carbon-950 border border-carbon-700 p-0.5 shrink-0">
            <button
              type="button"
              onClick={() => switchAppView('analysis')}
              className={`inline-flex items-center gap-1 sm:gap-1.5 h-full px-2 sm:px-3 rounded-md text-xs sm:text-[13px] font-bold transition ${
                appView === 'analysis'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <BarChart3 className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" />
              <span>{tr('Analyse', 'Analysis')}</span>
            </button>
            <button
              type="button"
              onClick={() => switchAppView('race')}
              className={`inline-flex items-center gap-1 sm:gap-1.5 h-full px-2 sm:px-3 rounded-md text-xs sm:text-[13px] font-bold transition ${
                appView === 'race'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <Flag className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" />
              <span>{tr('Rennen', 'Race')}</span>
            </button>
            <button
              type="button"
              onClick={openButtonBoard}
              title={tr('Touch-Buttonboard für Tablet & Smartphone öffnen (?view=board)', 'Open Touch Buttonboard for Tablet & Smartphone (?view=board)')}
              className="hidden md:inline-flex items-center gap-1.5 h-full px-2.5 rounded-md text-xs sm:text-[13px] font-bold text-slate-400 hover:text-cyan-300 border border-transparent transition"
            >
              <LayoutGrid className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" />
              <span>Board</span>
            </button>
          </div>

          {/* SimHub Ready/Game Pill: GREEN with active game when ready, RED "SimHub nicht bereit" when offline */}
          <button
            type="button"
            onClick={() => canEdit && setShowGameSwitcher(true)}
            disabled={!canEdit}
            className={`inline-flex items-center justify-center gap-1.5 h-10 px-2 sm:px-2.5 lg:px-3 rounded-lg text-xs font-semibold border transition shrink-0 ${
              simhubReady
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/45 hover:bg-emerald-500/25'
                : 'bg-rose-500/15 text-rose-300 border-rose-500/45 hover:bg-rose-500/25'
            } ${!canEdit ? 'cursor-default' : ''}`}
            title={
              simhubReady
                ? showingGt7Direct
                  ? tr(
                      `GT7 Direkt-UDP Live (${live?.packets_per_sec ?? 0} Hz${live?.gt7_relay_active ? ' • Relay aktiv' : ''}) — Klicken zum Simulator wechseln`,
                      `GT7 Direct UDP Live (${live?.packets_per_sec ?? 0} Hz${live?.gt7_relay_active ? ' • Relay active' : ''}) — Click to switch simulator`
                    )
                  : live?.simhub_connected
                    ? tr(
                        `SimHub Live (${live.packets_per_sec} Hz) • ${activeSimHubGameLabel.full || live.game} — Klicken zum Simulator wechseln`,
                        `SimHub Live (${live.packets_per_sec} Hz) • ${activeSimHubGameLabel.full || live.game} — Click to switch simulator`
                      )
                    : gt7DirectReady && !live?.simhub_running
                      ? tr(
                          'GT7 Direkt-UDP bereit (wartet auf PlayStation) — Klicken zum Simulator wechseln',
                          'GT7 Direct UDP ready (waiting for PlayStation) — Click to switch simulator'
                        )
                      : tr(
                          `SimHub bereit • ${activeSimHubGameLabel.full || 'Kein Spiel gewählt'} — Klicken zum Simulator wechseln`,
                          `SimHub ready • ${activeSimHubGameLabel.full || 'No game selected'} — Click to switch simulator`
                        )
                : tr(
                    'SimHub nicht bereit (nicht gestartet oder Plugin nicht aktiv)',
                    'SimHub not ready (not running or plugin inactive)'
                  )
            }
          >
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                live?.simhub_connected || showingGt7Direct
                  ? 'bg-emerald-400 animate-pulse'
                  : simhubReady
                    ? 'bg-emerald-400'
                    : 'bg-rose-500'
              }`}
            />
            {simhubReady ? (
              <>
                <span className="hidden lg:inline truncate max-w-[240px]">
                  {showingGt7Direct
                    ? `${tr('Gran Turismo 7 (Direkt)', 'Gran Turismo 7 (Direct)')}${live?.simhub_connected ? ' • Live' : ''}`
                    : gt7DirectReady && !live?.simhub_running && !live?.simhub_connected
                      ? tr('GT7 Direkt (Bereit)', 'GT7 Direct (Ready)')
                      : `${activeSimHubGameLabel.full || tr('SimHub bereit', 'SimHub ready')}${live?.simhub_connected ? ' • Live' : ''}`}
                </span>
                <span className="hidden min-[380px]:inline lg:hidden truncate max-w-[68px]">
                  {showingGt7Direct
                    ? 'GT7'
                    : activeSimHubGameLabel.short || tr('Bereit', 'Ready')}
                </span>
              </>
            ) : (
              <>
                <span className="hidden sm:inline whitespace-nowrap">
                  {tr('SimHub nicht bereit', 'SimHub not ready')}
                </span>
                <span className="hidden min-[380px]:inline sm:hidden whitespace-nowrap">Off</span>
              </>
            )}
          </button>
        </div>

        {/* Right: PROMINENT Fast Driver Switcher + Unified Quick Settings Menu (identical h-10 height!) */}
        <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
          {/* Fast, large-target Stint Driver Switcher (initials on mobile, full name from sm:) */}
          <button
            type="button"
            onClick={() => {
              if (!canEdit) return
              setShowQuickMenu(false)
              setShowDriverMenu((v) => !v)
            }}
            disabled={!canEdit}
            title={
              canEdit
                ? `${tr('Schneller Fahrerwechsel', 'Quick driver swap')}${activeRigDriver ? `: ${activeRigDriver}` : ''}`
                : `${tr('Aktueller Fahrer', 'Current driver')}${activeRigDriver ? `: ${activeRigDriver}` : ''}`
            }
            className={`inline-flex items-center gap-1 sm:gap-2 h-10 px-2 sm:px-3.5 rounded-lg text-xs sm:text-sm font-semibold border transition shadow-sm ${
              activeRigDriver
                ? 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-cyan-400/70'
                : 'bg-amber-500/15 text-amber-200 border-amber-400/50 hover:bg-amber-500/25'
            } ${!canEdit ? 'cursor-default' : ''}`}
          >
            {activeRigDriver ? (
              <User className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-cyan-400 shrink-0" />
            ) : (
              <UserX className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-amber-300 shrink-0" />
            )}
            <span className="sm:hidden font-mono font-extrabold tracking-tight">
              {activeRigDriver
                ? formatDriverInitials(activeRigDriver, auth?.rig_drivers || [])
                : '—'}
            </span>
            <span className="hidden sm:inline max-w-[160px] truncate">
              <span className="hidden md:inline text-slate-400 font-medium mr-1">
                {tr('Fahrer', 'Driver')}:
              </span>
              <strong className="font-bold">{activeRigDriver || tr('Keiner', 'None')}</strong>
            </span>
            {canEdit && <ChevronDown className="hidden sm:block w-3.5 h-3.5 opacity-80 shrink-0" />}
          </button>

          {/* Unified Quick Menu / Settings Button (holds Design, Wach, Audio, Funk, KI-Settings, Auth) */}
          <button
            type="button"
            onClick={() => {
              setShowDriverMenu(false)
              setShowQuickMenu((v) => !v)
            }}
            className={`relative inline-flex items-center gap-1 sm:gap-1.5 h-10 px-2 sm:px-3.5 rounded-lg text-xs sm:text-sm font-semibold border transition ${
              showQuickMenu
                ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400/60'
                : 'bg-carbon-800 text-slate-200 border-carbon-600 hover:border-slate-500 hover:text-white'
            }`}
            title={tr(
              'Schnell-Menü: Funk, Ton, Bildschirm wach, Design, Sprache, KI & Login',
              'Quick Menu: Radio, Audio, Wake Lock, Theme, Language, AI & Login'
            )}
          >
            <Menu className="w-4 h-4 shrink-0" />
            <span className="hidden sm:inline">{tr('Menü', 'Menu')}</span>
            {/* Live-status dots for all 3 Live & Audio toggles (+ missing AI key alert) */}
            {(wakeLock.enabled ||
              browserAudioEnabled ||
              (canEdit && Boolean(live?.radio_enabled)) ||
              (canEdit && !live?.gemini_configured)) && (
              <span className="flex items-center gap-0.5 ml-0.5">
                {wakeLock.enabled && (
                  <span
                    className="w-1.5 h-1.5 rounded-full bg-emerald-400"
                    title={tr('Bildschirm wach halten: EIN', 'Keep screen awake: ON')}
                  />
                )}
                {browserAudioEnabled && (
                  <span
                    className="w-1.5 h-1.5 rounded-full bg-emerald-400"
                    title={tr('Browser-Ton (Live-Funk): EIN', 'Browser Audio (Live Radio): ON')}
                  />
                )}
                {canEdit && live?.radio_enabled && (
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      live.radio_muted_by_wheel ? 'bg-amber-400' : 'bg-emerald-400'
                    }`}
                    title={
                      live.radio_muted_by_wheel
                        ? tr('Boxenfunk nach Runde: STUMM (Lenkrad)', 'Post-Lap Pit Radio: MUTED (Wheel)')
                        : tr('Boxenfunk nach Runde: EIN', 'Post-Lap Pit Radio: ON')
                    }
                  />
                )}
                {canEdit && !live?.gemini_configured && (
                  <span
                    className="w-1.5 h-1.5 rounded-full bg-rose-500"
                    title={tr('KI-API-Key fehlt', 'AI API key missing')}
                  />
                )}
              </span>
            )}
          </button>
        </div>
      </header>

      {/* Fast Race-Ready Driver Switcher Overlay (large touch targets on mobile/tablet & clean dropdown on desktop) */}
      {showDriverMenu && canEdit && (
        <div
          className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px] flex items-end sm:items-start sm:justify-end sm:pt-14 sm:pr-4 p-2 sm:p-0"
          onClick={() => setShowDriverMenu(false)}
        >
          <div
            className="w-full sm:w-80 rounded-2xl sm:rounded-xl bg-carbon-900 border border-cyan-500/40 shadow-2xl p-3.5 space-y-3 max-h-[82dvh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-2 pb-2 border-b border-carbon-700">
              <div>
                <div className="text-xs font-extrabold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                  <User className="w-4 h-4" />
                  {tr('Schneller Fahrerwechsel', 'Quick Driver Swap')}
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                  {tr(
                    '1-Tap Stint-Wechsel — neue Runden & Sessions laufen sofort unter dem gewählten Fahrer.',
                    '1-tap stint swap — new laps & sessions immediately record under the selected driver.'
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowDriverMenu(false)}
                className="p-1.5 rounded-lg bg-carbon-800 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-1.5">
              {(auth?.rig_drivers ?? []).map((drv) => {
                const isActive = activeRigDriver.toLowerCase() === drv.toLowerCase()
                const isAccount = (auth?.users ?? []).some(
                  (u) => u.username.toLowerCase() === drv.toLowerCase()
                )
                return (
                  <div key={drv} className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleSelectRigDriver(drv)}
                      className={`flex-1 flex items-center justify-between px-3.5 py-3 rounded-xl text-sm transition ${
                        isActive
                          ? 'bg-cyan-500/20 text-cyan-100 font-extrabold border-2 border-cyan-400/70'
                          : 'bg-carbon-950/70 text-slate-200 hover:bg-carbon-800 border border-carbon-700 font-semibold'
                      }`}
                    >
                      <span className="flex items-center gap-2.5 truncate">
                        <User className="w-4 h-4 shrink-0 text-cyan-400" />
                        <span className="truncate">{drv}</span>
                      </span>
                      {isActive && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-cyan-500/25 text-cyan-200">
                          {tr('AM LENKRAD', 'DRIVING')}
                        </span>
                      )}
                    </button>
                    {!isAccount && (
                      <button
                        type="button"
                        onClick={() => handleRemoveRigDriver(drv)}
                        title={tr(`${drv} aus Team-Liste entfernen`, `Remove ${drv} from team roster`)}
                        className="p-2.5 text-slate-500 hover:text-rose-400 hover:bg-carbon-800 rounded-xl border border-transparent hover:border-rose-500/30"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                )
              })}

              <button
                type="button"
                onClick={() => handleSelectRigDriver('')}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs sm:text-sm transition ${
                  !activeRigDriver
                    ? 'bg-amber-500/15 text-amber-200 font-bold border border-amber-400/50'
                    : 'bg-carbon-950/50 text-slate-400 hover:bg-carbon-800 border border-carbon-800'
                }`}
              >
                <span className="flex items-center gap-2">
                  <UserX className="w-4 h-4 shrink-0" />
                  {tr('Ohne Fahrer (Nicht angemeldet)', 'No Driver (Unassigned)')}
                </span>
                {!activeRigDriver && <span className="text-[10px] font-bold">{tr('AKTIV', 'ACTIVE')}</span>}
              </button>
            </div>

            <form onSubmit={handleAddRigDriver} className="flex gap-2 pt-2 border-t border-carbon-700">
              <input
                type="text"
                value={newRigDriverName}
                onChange={(e) => setNewRigDriverName(e.target.value)}
                placeholder={tr('Neuer Team-Fahrer (z. B. Alex)', 'New team driver (e.g. Alex)')}
                className="flex-1 min-w-0 bg-carbon-950 border border-carbon-700 rounded-xl px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-cyan-400"
              />
              <button
                type="submit"
                disabled={!newRigDriverName.trim()}
                title={tr('Fahrer hinzufügen & aktivieren', 'Add & activate driver')}
                className="px-3.5 py-2 rounded-xl bg-cyan-500 text-carbon-950 font-bold hover:bg-cyan-400 disabled:opacity-40 transition flex items-center gap-1"
              >
                <UserPlus className="w-4 h-4" />
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Unified Quick Menu Popover / Sheet (Audio, Wake Lock, Radio, Design, KI Settings, SimHub & Auth) */}
      {showQuickMenu && (
        <div
          className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px] flex items-end sm:items-start sm:justify-end sm:pt-14 sm:pr-4 p-2 sm:p-0"
          onClick={() => setShowQuickMenu(false)}
        >
          <div
            className="w-full sm:w-80 rounded-2xl sm:rounded-xl bg-carbon-900 border border-carbon-600 shadow-2xl p-3 space-y-2.5 max-h-[88dvh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between pb-2 border-b border-carbon-700 gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <img src="/icons/icon-192.png" alt="" className="w-5 h-5 rounded shrink-0" />
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-xs font-bold text-slate-100">
                      {tr('Steuerung & Einstellungen', 'Controls & Settings')}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setShowQuickMenu(false)
                        setSettingsTab('about')
                      }}
                      title={`${versionBuildTooltip} — ${tr('Über das Projekt öffnen', 'Open About')}`}
                      className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-carbon-950 text-slate-300 hover:text-cyan-300 border border-carbon-800 hover:border-cyan-400/60 whitespace-nowrap transition"
                    >
                      {versionBadgeLabel}
                    </button>
                  </div>
                  {versionSubline && (
                    <div className="text-[10px] font-mono text-slate-500 mt-0.5 truncate">
                      {versionSubline}
                    </div>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowQuickMenu(false)}
                className="p-1.5 rounded-lg bg-carbon-800 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Prominent Touch Buttonboard Entry (1-tap on Phone & Tablet) */}
            <button
              type="button"
              onClick={openButtonBoard}
              className="w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
            >
              <span className="flex items-center gap-2 min-w-0">
                <LayoutGrid className="w-4 h-4 text-slate-400 shrink-0" />
                <span className="truncate">{tr('Touch-Buttonboard (Rig)', 'Touch Buttonboard (Rig)')}</span>
              </span>
              <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-slate-400 shrink-0">
                {tr('Öffnen', 'Open')}
                <ChevronRight className="w-3.5 h-3.5 opacity-70" />
              </span>
            </button>

            {/* Prominent Simulator Switcher Entry (Unified Secondary Button + Ampel Badge) */}
            {canEdit && (
              <button
                type="button"
                onClick={() => {
                  setShowQuickMenu(false)
                  setShowGameSwitcher(true)
                }}
                className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
              >
                <span className="flex items-center gap-2 min-w-0">
                  <Gamepad2 className="w-4 h-4 text-slate-400 shrink-0" />
                  <span className="truncate">{tr('Simulator wechseln', 'Switch Simulator')}</span>
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 ${
                    simhubReady
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : 'bg-rose-500/15 text-rose-300 border-rose-500/40'
                  }`}
                >
                  {simhubReady ? activeSimHubGameLabel.short || tr('Bereit', 'Ready') : 'Offline'}
                  <ChevronRight className="w-3 h-3 opacity-80" />
                </span>
              </button>
            )}

            {/* Quick Toggles (Unified Secondary Button surface + consistent Emerald=EIN / Neutral=AUS badge) */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5">
                Live &amp; Audio
              </div>

              <button
                type="button"
                onClick={wakeLock.toggle}
                className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/60 transition"
              >
                <span className="flex items-center gap-2">
                  <Sun className="w-4 h-4 text-slate-400 shrink-0" />
                  {tr('Bildschirm wach halten', 'Keep screen awake')}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full font-mono text-[10px] font-bold border ${
                    wakeLock.enabled
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : 'bg-carbon-950 text-slate-400 border-carbon-700'
                  }`}
                >
                  {wakeLock.enabled ? tr('EIN', 'ON') : tr('AUS', 'OFF')}
                </span>
              </button>

              <button
                type="button"
                onClick={toggleBrowserAudio}
                className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/60 transition"
              >
                <span className="flex items-center gap-2">
                  {browserAudioEnabled ? (
                    <Volume2 className="w-4 h-4 text-slate-400 shrink-0" />
                  ) : (
                    <VolumeX className="w-4 h-4 text-slate-400 shrink-0" />
                  )}
                  {tr('Browser-Ton (Live-Funk)', 'Browser Audio (Live Radio)')}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full font-mono text-[10px] font-bold border ${
                    browserAudioEnabled
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : 'bg-carbon-950 text-slate-400 border-carbon-700'
                  }`}
                >
                  {browserAudioEnabled ? tr('EIN', 'ON') : tr('AUS', 'OFF')}
                </span>
              </button>

              {canEdit && (
                <button
                  type="button"
                  onClick={handleToggleRadio}
                  className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/60 transition"
                >
                  <span className="flex items-center gap-2">
                    {live?.radio_enabled && !live?.radio_muted_by_wheel ? (
                      <Radio className="w-4 h-4 text-slate-400 shrink-0" />
                    ) : (
                      <VolumeX className="w-4 h-4 text-slate-400 shrink-0" />
                    )}
                    {tr('Boxenfunk (Training & Rennen)', 'Pit Radio (Practice & Race)')}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full font-mono text-[10px] font-bold border ${
                      live?.radio_muted_by_wheel
                        ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                        : live?.radio_enabled
                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                          : 'bg-carbon-950 text-slate-400 border-carbon-700'
                    }`}
                  >
                    {live?.radio_muted_by_wheel
                      ? 'MUTE'
                      : live?.radio_enabled
                        ? tr('EIN', 'ON')
                        : tr('AUS', 'OFF')}
                  </span>
                </button>
              )}
            </div>

            {/* Settings & SimHub Diagnosis (Unified Secondary Buttons + Ampel Status) */}
            {canEdit && (
              <div className="space-y-1.5 pt-2 border-t border-carbon-800">
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5">
                  {tr('System & KI', 'System & AI')}
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setShowQuickMenu(false)
                    setSettingsTab('llm')
                  }}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold border transition ${
                    live?.gemini_configured
                      ? 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-cyan-400/60'
                      : 'bg-rose-500/15 text-rose-200 border-rose-500/45 hover:bg-rose-500/25'
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <Settings className={`w-4 h-4 shrink-0 ${live?.gemini_configured ? 'text-slate-400' : 'text-rose-400'}`} />
                    {live?.gemini_configured
                      ? `${tr('KI & Funk', 'AI & Radio')} (${live.active_voice || 'OK'})`
                      : tr('KI & Funk einrichten', 'Configure AI & Radio')}
                  </span>
                  <span
                    className={`inline-flex items-center gap-0.5 text-[10px] font-bold ${
                      live?.gemini_configured ? 'text-emerald-400' : 'text-rose-300'
                    }`}
                  >
                    {live?.gemini_configured ? 'OK' : tr('Key fehlt', 'No key')}
                    <ChevronRight className="w-3.5 h-3.5 opacity-70" />
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setShowQuickMenu(false)
                    setSettingsTab('simhub')
                  }}
                  className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/60 transition"
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <Activity className="w-4 h-4 text-slate-400 shrink-0" />
                    <span className="truncate">
                      {gt7DirectLive
                        ? `GT7 ${tr('Direkt-UDP', 'Direct UDP')} (${live?.packets_per_sec ?? 0} Hz)`
                        : live?.simhub_connected
                          ? `SimHub Live (${live.packets_per_sec} Hz)`
                          : tr('SimHub & GT7 Direkt-UDP', 'SimHub & GT7 Direct UDP')}
                    </span>
                  </span>
                  <span
                    className={`inline-flex items-center gap-0.5 text-[10px] font-bold shrink-0 ${
                      simhubReady ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {simhubReady ? tr('Bereit', 'Ready') : 'Offline'}
                    <ChevronRight className="w-3.5 h-3.5 opacity-70" />
                  </span>
                </button>
              </div>
            )}

            {/* Quick Language Switcher (DE / EN) */}
            <div className="space-y-1.5 pt-2 border-t border-carbon-800">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5" />
                {tr('Sprache / Language', 'Language / Sprache')}
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {[
                  { id: 'en' as Language, label: 'English (EN)' },
                  { id: 'de' as Language, label: 'Deutsch (DE)' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => handleSwitchLanguage(opt.id)}
                    className={`px-2.5 py-2 rounded-lg text-[11px] border transition font-semibold ${
                      lang === opt.id
                        ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400/50 font-bold'
                        : 'bg-carbon-800 text-slate-300 border-carbon-600 hover:border-cyan-400/50'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* PWA App Install Button / Status */}
            <div className="space-y-1.5 pt-2 border-t border-carbon-800">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5">
                App (PWA)
              </div>
              {pwaStandalone ? (
                <div className="px-1 py-0.5 text-[11px] font-medium text-emerald-400 flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" />
                  {tr('Läuft im App-Vollbildmodus (PWA aktiv)', 'Running in standalone app mode (PWA active)')}
                </div>
              ) : pwaPrompt ? (
                <button
                  type="button"
                  onClick={handleInstallPwa}
                  className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-bold bg-cyan-500/20 text-cyan-200 border border-cyan-400/60 hover:bg-cyan-500/30 transition"
                >
                  <span className="flex items-center gap-2">
                    <Download className="w-4 h-4 shrink-0" />
                    {tr('Als App installieren', 'Install as App')}
                  </span>
                  <span className="text-[10px] font-mono text-cyan-300">PWA</span>
                </button>
              ) : (
                <div className="px-3 py-2 rounded-xl bg-carbon-950 border border-carbon-800 text-[11px] text-slate-400 leading-snug">
                  {!window.isSecureContext
                    ? tr(
                        'Für App-Installation bitte über deine HTTPS-URL (LAN-Proxy) öffnen.',
                        'Open via your HTTPS URL (LAN reverse proxy) to install as a PWA.'
                      )
                    : pwaSwReady
                      ? tr(
                          'PWA bereit (HTTPS & SW aktiv) — im Browser-Menü (⋮) „Zum Startbildschirm hinzufügen“ wählen.',
                          'PWA ready (HTTPS & SW active) — choose "Add to Home Screen" in your browser menu (⋮).'
                        )
                      : tr(
                          'PWA-Status: HTTPS aktiv, Service Worker lädt (ggf. einmal neu laden).',
                          'PWA status: HTTPS active, Service Worker loading (reload once if needed).'
                        )}
                </div>
              )}
            </div>

            {/* Theme Picker */}
            <div className="space-y-1.5 pt-2 border-t border-carbon-800">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-0.5 flex items-center gap-1.5">
                <Palette className="w-3.5 h-3.5" />
                {tr('Farbdesign', 'Color Theme')}
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {THEMES.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTheme(t.id)}
                    className={`flex items-center gap-2 px-2.5 py-2 rounded-lg text-[11px] border transition text-left ${
                      theme === t.id
                        ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400/50 font-bold'
                        : 'bg-carbon-950 text-slate-300 border-carbon-800 hover:border-carbon-600'
                    }`}
                  >
                    <span
                      className="w-3.5 h-3.5 rounded-full border border-white/25 shrink-0"
                      style={{ background: `linear-gradient(135deg, ${t.bg} 45%, ${t.swatch} 55%)` }}
                    />
                    <span className="truncate">{t.name}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* About / License & Credits */}
            <div className="pt-2 border-t border-carbon-800">
              <button
                type="button"
                onClick={() => {
                  setShowQuickMenu(false)
                  setSettingsTab('about')
                }}
                className="w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-semibold bg-carbon-800 text-slate-200 border border-carbon-600 hover:border-cyan-400/70 transition"
              >
                <span className="flex items-center gap-2">
                  <Info className="w-4 h-4 text-slate-400 shrink-0" />
                  {tr('Über / Lizenz & Credits', 'About / License & Credits')}
                </span>
                <ChevronRight className="w-3.5 h-3.5 opacity-70" />
              </button>
            </div>

            {/* Account / Role */}
            {auth?.auth_enabled && (
              <div className="pt-2 border-t border-carbon-800">
                {auth.authenticated ? (
                  <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl bg-carbon-950 border border-carbon-800">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-200 truncate">
                      {auth.role === 'driver' ? (
                        <Shield className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      ) : (
                        <Eye className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      )}
                      {auth.role === 'driver'
                        ? `${tr('Fahrer', 'Driver')}: ${auth.username}`
                        : `${tr('Beobachter', 'Spectator')}: ${auth.username}`}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setShowQuickMenu(false)
                        handleLogout()
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-rose-300 hover:border-rose-500/40 transition shrink-0"
                    >
                      <LogOut className="w-3.5 h-3.5" />
                      {tr('Abmelden', 'Sign Out')}
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-200">
                      <Eye className="w-3.5 h-3.5 shrink-0" />
                      {tr('Beobachter (Nur Lesen)', 'Spectator (Read-Only)')}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setShowQuickMenu(false)
                        setShowLoginModal(true)
                      }}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-cyan-500/20 text-cyan-200 border border-cyan-400/50 hover:bg-cyan-500/30 transition shrink-0"
                    >
                      <LogIn className="w-3.5 h-3.5" />
                      {tr('Anmelden', 'Sign In')}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Main Content: Either Pitwall Race Mode or Responsive Telemetry Analysis */}
      {appView === 'race' ? (
        <div className="flex-1 overflow-y-auto">
          <RaceModeView
            geminiConfigured={Boolean(live?.gemini_configured)}
            canEdit={canEdit}
            activeRigDriver={activeRigDriver}
            activeSimGame={activeSimHubGameRaw}
            radioEnabled={Boolean(live?.radio_enabled)}
            radioMutedByWheel={Boolean(live?.radio_muted_by_wheel)}
            onToggleRadio={handleToggleRadio}
            onOpenDriverSwitcher={() => canEdit && setShowDriverMenu(true)}
          />
        </div>
      ) : isMobile ? (
        /* SMARTPHONE VIEW (<768px): Persistent Lap Stepper + Single-column stacked flow + 4-Tab Bottom Navigation */
        <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
          {/* Persistent Mobile Lap Selector Bar (visible in Überblick, Telemetrie & KI-Coach!) */}
          {mobileAnalysisTab !== 'sessions' && laps.length > 0 && (
            <div className="shrink-0 bg-carbon-900 border-b border-carbon-700 px-2.5 py-2 flex items-center gap-2 z-20">
              <div className="flex-1 flex items-center gap-1 bg-carbon-950 border border-carbon-700 rounded-lg px-1 py-0.5 min-w-0">
                <button
                  type="button"
                  onClick={() => stepLap(-1)}
                  disabled={!canPrevLap}
                  title={tr('Vorherige Runde', 'Previous lap')}
                  className="p-1.5 rounded text-slate-300 hover:text-cyan-300 disabled:opacity-30 shrink-0"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <select
                  value={selectedLapId ?? ''}
                  onChange={(e) => setSelectedLapId(Number(e.target.value))}
                  aria-label={tr('Runde wählen', 'Select lap')}
                  className="flex-1 min-w-0 bg-transparent text-xs font-mono tabular-nums text-cyan-300 focus:outline-none truncate"
                >
                  {laps.map((l) => {
                    const isPb =
                      l.delta_to_best_s !== null && Math.abs(l.delta_to_best_s) < 0.001 && l.is_valid
                    return (
                      <option key={l.id} value={l.id} className="bg-carbon-900 text-slate-100">
                        {tr('R', 'L')}#{l.lap_number} — {formatLapTime(l.lap_time_s)}{' '}
                        {isPb ? '(PB)' : `(${formatDelta(l.delta_to_best_s)})`}
                      </option>
                    )
                  })}
                </select>
                <button
                  type="button"
                  onClick={() => stepLap(1)}
                  disabled={!canNextLap}
                  title={tr('Nächste Runde', 'Next lap')}
                  className="p-1.5 rounded text-slate-300 hover:text-cyan-300 disabled:opacity-30 shrink-0"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
              <button
                type="button"
                onClick={() => setAutoFollowLive((v) => !v)}
                className={`px-2.5 py-2 rounded-lg text-[11px] font-bold border shrink-0 ${
                  autoFollowLive
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                    : 'bg-carbon-800 text-slate-400 border-carbon-700'
                }`}
              >
                Live {autoFollowLive ? tr('AN', 'ON') : tr('AUS', 'OFF')}
              </button>
            </div>
          )}

          <div className="flex-1 min-h-0 overflow-y-auto pb-20">
            {mobileAnalysisTab === 'sessions' && (
              <div className="h-full">
                {renderSessionSidebar({ fullWidth: true, closeOnPick: true })}
              </div>
            )}

            {mobileAnalysisTab === 'overview' && (
              <div className="p-2.5 space-y-2.5">
                <LiveBoard
                  collapsed={panels.liveCollapsed}
                  onToggleCollapse={() => togglePanel('liveCollapsed')}
                  onWheelEvent={handleWheelEvent}
                />

                {!comparison ? (
                  <div className="py-12 px-4 text-center space-y-3">
                    <p className="text-sm text-slate-400">
                      {tr('Wähle zuerst eine Session und Runde aus.', 'Select a session and lap first.')}
                    </p>
                    <button
                      type="button"
                      onClick={() => setMobileAnalysisTab('sessions')}
                      className="px-4 py-2.5 rounded-xl bg-cyan-500/20 text-cyan-200 border border-cyan-400/50 text-xs font-bold"
                    >
                      {tr('Zu den Sessions wechseln', 'Go to Sessions')}
                    </button>
                  </div>
                ) : (
                  <>
                    {/* Mobile Summary Card */}
                    <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-3 space-y-2.5">

                      {/* Stacked Car Card + Times */}
                      <div className="relative bg-carbon-950 border border-carbon-800 rounded-xl overflow-hidden min-h-[92px] flex flex-col justify-end">
                        {activeCarImgUrl ? (
                          <>
                            <AuthImg
                              src={activeCarImgUrl}
                              alt={comparison.session.car_model}
                              className="absolute inset-0 w-full h-full object-cover"
                            />
                            <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/25 to-transparent" />
                            <div className="relative z-10 px-3 py-2 flex items-end justify-between gap-2">
                              <div className="min-w-0">
                                <div className="text-xs font-bold text-white truncate">
                                  {comparison.session.car_model}
                                </div>
                                <div className="text-[11px] text-slate-300 truncate">
                                  {comparison.session.track_name}
                                </div>
                              </div>
                              <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-black/60 text-cyan-300 shrink-0">
                                {comparison.session.driver_label || tr('Ohne Fahrer', 'No driver')}
                              </span>
                            </div>
                          </>
                        ) : (
                          <div className="p-3 flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="text-xs font-bold text-slate-100 truncate">
                                {comparison.session.car_model}
                              </div>
                              <div className="text-[11px] text-slate-400 truncate">
                                {comparison.session.track_name}
                              </div>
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
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 disabled:opacity-40 shrink-0"
                              >
                                <Sparkles className="w-3.5 h-3.5" />
                                {tr('Bild', 'Photo')}
                              </button>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Clean 2-col time metrics */}
                      <div className="grid grid-cols-2 gap-2">
                        <div className="bg-carbon-950 border border-carbon-800 rounded-lg p-2.5">
                          <div className="text-[10px] uppercase text-slate-400">
                            {tr('Runde', 'Lap')} #{comparison.lap.lap_number}
                          </div>
                          <div className="text-lg font-bold font-mono tabular-nums text-cyan-300">
                            {formatLapTime(comparison.lap.lap_time_s)}
                          </div>
                        </div>
                        <div className="bg-carbon-950 border border-carbon-800 rounded-lg p-2.5">
                          <div className="text-[10px] uppercase text-slate-400">
                            Delta • Vmax {comparison.lap.max_speed_kmh.toFixed(0)}
                          </div>
                          <div
                            className={`text-lg font-bold font-mono tabular-nums ${
                              comparison.total_delta_s > 0.05
                                ? 'text-rose-400'
                                : comparison.total_delta_s < -0.05
                                  ? 'text-emerald-400'
                                  : 'text-slate-200'
                            }`}
                          >
                            {formatDelta(comparison.total_delta_s)}
                          </div>
                        </div>
                      </div>

                      {/* Sectors */}
                      {comparison.sector_summary && (
                        <div className="grid grid-cols-3 gap-1.5 font-mono tabular-nums">
                          {comparison.sector_summary.sectors.map((sec) => {
                            const badgeCls =
                              sec.status === 'purple'
                                ? 'bg-fuchsia-500/20 border-fuchsia-500/50 text-fuchsia-200'
                                : sec.status === 'green'
                                  ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                                  : sec.status === 'yellow'
                                    ? 'bg-amber-500/15 border-amber-500/40 text-amber-200'
                                    : 'bg-carbon-950 border-carbon-800 text-slate-300'
                            return (
                              <div key={sec.sector} className={`px-2 py-1.5 rounded-lg border text-center ${badgeCls}`}>
                                <div className="text-[10px] font-bold opacity-80">S{sec.sector}</div>
                                <div className="text-xs font-bold">
                                  {sec.lap_s !== null ? `${sec.lap_s.toFixed(2)}s` : '—'}
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      )}

                      {comparison.lap.incident_tag && (
                        <div className="px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-500/15 text-amber-200 border border-amber-500/40">
                          {comparison.lap.incident_detail || `${tr('Vorfall', 'Incident')}: ${comparison.lap.incident_tag}`}
                        </div>
                      )}

                      {/* Top Focus Corners -> jumps straight to Telemetry zoomed! */}
                      {comparison.top_focus_corners.length > 0 && (
                        <div className="bg-carbon-950 border border-rose-500/30 rounded-lg p-2.5 space-y-1.5">
                          <div className="text-[10px] uppercase tracking-wider text-rose-300 font-bold">
                            {tr('Top Hebel (Tippen → Telemetrie)', 'Top Focus Corners (Tap → Telemetry)')}
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {comparison.top_focus_corners.map((c) => (
                              <button
                                key={c.corner_index}
                                type="button"
                                onClick={() => {
                                  setSelectedCorner(c)
                                  setSelectedStraight(null)
                                  setMobileAnalysisTab('telemetry')
                                }}
                                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-rose-500/15 text-rose-200 border border-rose-500/40"
                              >
                                {c.name}{' '}
                                {!isSelfCheck && `(${c.time_loss_s > 0 ? '+' : ''}${c.time_loss_s.toFixed(2)}s)`}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* 2D Track Map in full mobile width */}
                    <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-2.5">
                      <TrackMap2D
                        traces={comparison.traces}
                        corners={comparison.corners}
                        selectedCornerIndex={selectedCorner?.corner_index ?? null}
                        hoverDistM={hoverDistM}
                        onSelectCorner={(c) => {
                          setSelectedCorner(c)
                          if (c) setMobileAnalysisTab('telemetry')
                        }}
                      />
                    </div>
                  </>
                )}
              </div>
            )}

            {mobileAnalysisTab === 'telemetry' && (
              <div className="p-2.5 space-y-2.5">
                {!comparison ? (
                  <div className="py-12 text-center text-sm text-slate-400">
                    {tr('Bitte zuerst im Tab „Sessions“ eine Runde wählen.', 'Please select a lap in the Sessions tab first.')}
                  </div>
                ) : (
                  <>
                    {(selectedCorner || selectedStraight) && (
                      <div className="flex items-center justify-between bg-cyan-500/10 border border-cyan-500/40 rounded-lg px-3 py-2 text-xs text-cyan-200">
                        <span className="font-semibold truncate">
                          Zoom: {selectedCorner ? selectedCorner.name : selectedStraight?.name}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedCorner(null)
                            setSelectedStraight(null)
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-cyan-500/20 text-cyan-200 font-bold shrink-0"
                        >
                          <RotateCcw className="w-3 h-3" /> Reset
                        </button>
                      </div>
                    )}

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

                    <TelemetryCharts
                      traces={comparison.traces}
                      selectedCorner={selectedCorner}
                      selectedStraight={selectedStraight}
                      lapLabel={`${tr('R', 'L')}#${comparison.lap.lap_number}`}
                      refLabel={`Ref #${comparison.reference_lap.lap_number}`}
                      collapsed={false}
                      onToggleCollapse={() => {}}
                      onHoverDist={setHoverDistM}
                    />
                  </>
                )}
              </div>
            )}

            {mobileAnalysisTab === 'coach' && (
              <div className="h-full">
                {comparison ? (
                  <CoachPanel
                    comparison={comparison}
                    debrief={debrief}
                    loadingDebrief={loadingDebrief}
                    geminiConfigured={Boolean(live?.gemini_configured)}
                    canEdit={canEdit}
                    onRefreshDebrief={(opts) => fetchDebrief(comparison.lap.id, opts)}
                    fullWidth
                  />
                ) : (
                  <div className="py-12 text-center text-sm text-slate-400">
                    {tr('Wähle zuerst im Tab „Sessions“ eine Runde aus.', 'Select a lap in the Sessions tab first.')}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Mobile Fixed Bottom Navigation Bar (4 thumb-sized tabs) */}
          <nav className="fixed bottom-0 inset-x-0 z-30 h-16 bg-carbon-900/95 backdrop-blur border-t border-carbon-700 grid grid-cols-4 px-1">
            {[
              { id: 'sessions' as const, label: 'Sessions', icon: List },
              { id: 'overview' as const, label: tr('Überblick', 'Overview'), icon: LayoutDashboard },
              { id: 'telemetry' as const, label: tr('Telemetrie', 'Telemetry'), icon: BarChart3 },
              { id: 'coach' as const, label: tr('KI-Coach', 'AI Coach'), icon: Bot },
            ].map((t) => {
              const Icon = t.icon
              const active = mobileAnalysisTab === t.id
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setMobileAnalysisTab(t.id)}
                  className={`flex flex-col items-center justify-center gap-1 text-[11px] font-bold transition ${
                    active ? 'text-cyan-300' : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <div
                    className={`px-3 py-1 rounded-full transition ${
                      active ? 'bg-cyan-500/20 border border-cyan-500/40' : ''
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                  </div>
                  <span>{t.label}</span>
                </button>
              )
            })}
          </nav>
        </div>
      ) : (
      /* TABLET (768-1279px with Slide-Over Drawers) & DESKTOP (>=1280px with 3-Column Docked Sidebars) */
      <div className="flex-1 flex min-h-0 overflow-hidden relative">
        {/* Desktop Docked Left Sidebar */}
        {isDesktop && (
          <div
            className={`shrink-0 h-full overflow-hidden transition-all duration-200 ease-out flex ${
              panels.leftOpen ? 'w-80' : 'w-8'
            }`}
          >
            {panels.leftOpen ? (
              renderSessionSidebar({ onCollapse: () => togglePanel('leftOpen') })
            ) : (
              <button
                onClick={() => togglePanel('leftOpen')}
                title={tr('Sessions & Runden ausschieben', 'Expand Sessions & Laps')}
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
        )}

        {/* Tablet Slide-Over Left Drawer (Sessions) */}
        {isTablet && tabletDrawer === 'left' && (
          <div
            className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[2px] flex"
            onClick={() => setTabletDrawer(null)}
          >
            <div
              className="w-[340px] max-w-[90vw] h-full shadow-2xl border-r border-carbon-600"
              onClick={(e) => e.stopPropagation()}
            >
              {renderSessionSidebar({
                fullWidth: true,
                onCollapse: () => setTabletDrawer(null),
                closeOnPick: true,
              })}
            </div>
          </div>
        )}

        {/* Tablet Slide-Over Right Drawer (KI-Coach) */}
        {isTablet && tabletDrawer === 'right' && comparison && (
          <div
            className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[2px] flex justify-end"
            onClick={() => setTabletDrawer(null)}
          >
            <div
              className="w-[390px] max-w-[92vw] h-full shadow-2xl border-l border-carbon-600"
              onClick={(e) => e.stopPropagation()}
            >
              <CoachPanel
                comparison={comparison}
                debrief={debrief}
                loadingDebrief={loadingDebrief}
                geminiConfigured={Boolean(live?.gemini_configured)}
                canEdit={canEdit}
                onRefreshDebrief={(opts) => fetchDebrief(comparison.lap.id, opts)}
                onCollapse={() => setTabletDrawer(null)}
                fullWidth
              />
            </div>
          </div>
        )}

        {/* Center Telemetry Area — Full 100% width on Tablet! */}
        <main className="flex-1 overflow-y-auto p-3 space-y-3 min-w-0">
          {/* Tablet Quick Drawer Bar (Sessions & KI-Coach 1-tap overlay buttons) */}
          {isTablet && (
            <div className="flex items-center justify-between gap-2 bg-carbon-900 border border-carbon-700 rounded-xl px-3 py-2">
              <button
                type="button"
                onClick={() => setTabletDrawer('left')}
                className="inline-flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
              >
                <PanelLeftOpen className="w-4 h-4 text-cyan-400" />
                {tr(`Sessions & Runden (${sessions.length})`, `Sessions & Laps (${sessions.length})`)}
              </button>
              {comparison && (
                <button
                  type="button"
                  onClick={() => setTabletDrawer('right')}
                  className="inline-flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
                >
                  <Bot className="w-4 h-4 text-cyan-400" />
                  {tr('KI-Coach & Boxenfunk', 'AI Coach & Radio')}
                </button>
              )}
            </div>
          )}

          <LiveBoard
            collapsed={panels.liveCollapsed}
            onToggleCollapse={() => togglePanel('liveCollapsed')}
            onWheelEvent={handleWheelEvent}
          />

          {!comparison ? (
            <div className="h-64 flex items-center justify-center text-sm text-slate-500">
              {tr(
                'Wähle links eine Session und Runde aus, um die Telemetrie zu analysieren.',
                'Select a session and lap on the left to inspect telemetry.'
              )}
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
                      {tr('Runden-Überblick', 'Lap Overview')}
                    </button>

                    {/* Compact Lap Stepper (works even when left sidebar is collapsed!) */}
                    {laps.length > 0 && (
                      <div className="inline-flex items-center gap-1 bg-carbon-950 border border-carbon-700 rounded-md px-1 py-0.5">
                        <button
                          type="button"
                          onClick={() => stepLap(-1)}
                          disabled={!canPrevLap}
                          title={tr('Vorherige Runde (Pfeiltaste links)', 'Previous lap (Left arrow)')}
                          className="p-0.5 rounded text-slate-300 hover:text-cyan-300 hover:bg-carbon-800 disabled:opacity-30 transition"
                        >
                          <ChevronLeft className="w-3.5 h-3.5" />
                        </button>
                        <select
                          value={selectedLapId ?? ''}
                          onChange={(e) => setSelectedLapId(Number(e.target.value))}
                          className="bg-transparent text-xs font-mono tabular-nums text-cyan-300 focus:outline-none cursor-pointer px-1"
                          title={tr('Runde direkt wählen', 'Select lap')}
                        >
                          {laps.map((l) => {
                            const isPb =
                              l.delta_to_best_s !== null && Math.abs(l.delta_to_best_s) < 0.001 && l.is_valid
                            return (
                              <option key={l.id} value={l.id} className="bg-carbon-900 text-slate-100">
                                {tr('Runde', 'Lap')} #{l.lap_number} — {formatLapTime(l.lap_time_s)}{' '}
                                {isPb ? '(PB)' : `(${formatDelta(l.delta_to_best_s)})`}
                              </option>
                            )
                          })}
                        </select>
                        <button
                          type="button"
                          onClick={() => stepLap(1)}
                          disabled={!canNextLap}
                          title={tr('Nächste Runde (Pfeiltaste rechts)', 'Next lap (Right arrow)')}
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
                      <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                        <User className="w-3 h-3 shrink-0" />
                        {comparison.session.driver_label}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs text-amber-300">
                        <UserX className="w-3 h-3 shrink-0" />
                        {tr('Nicht angemeldet', 'Unassigned')}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setAutoFollowLive((v) => !v)}
                      title={tr(
                        'Springt nach jeder abgeschlossenen Live-Runde automatisch auf die neue Runde',
                        'Automatically jumps to each newly completed live lap'
                      )}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-200 border border-carbon-600 hover:border-cyan-400/70 transition"
                    >
                      <Activity className="w-3 h-3 text-slate-400" />
                      <span>Live-Follow</span>
                      <span
                        className={`px-1.5 py-0.2 rounded font-mono text-[10px] font-bold ${
                          autoFollowLive
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-carbon-950 text-slate-400'
                        }`}
                      >
                        {autoFollowLive ? tr('AN', 'ON') : tr('AUS', 'OFF')}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => togglePanel('kpiCollapsed')}
                      title={
                        panels.kpiCollapsed
                          ? tr('Überblick aufklappen', 'Expand overview')
                          : tr('Überblick einklappen', 'Collapse overview')
                      }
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
                  <div className="grid grid-cols-1 sm:grid-cols-2 2xl:grid-cols-5 gap-2.5 mt-2">
                    {/* Showroom Car Card (locally cached per car model) */}
                    <div className="relative bg-carbon-950 border border-carbon-800 rounded-lg overflow-hidden min-h-[96px] group flex flex-col justify-end">
                      {activeCarImgUrl ? (
                        <>
                          <AuthImg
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
                              title={tr('Showroom-Bild neu generieren', 'Regenerate showroom photo')}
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
                                  ? tr('Einmalig ein Showroom-Bild für dieses Auto erzeugen', 'Generate a showroom photo for this car once')
                                  : tr('Bitte zuerst Gemini API-Key eintragen', 'Please configure Gemini API key first')
                              }
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 hover:bg-cyan-500/30 disabled:opacity-40 transition"
                            >
                              <Sparkles className="w-3 h-3" />
                              {generatingCarSlug === activeCarSlug
                                ? tr('Generiere...', 'Generating...')
                                : tr('Auto-Bild', 'Car Photo')}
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
                        {tr('Gewählte Runde', 'Selected Lap')} #{comparison.lap.lap_number}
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
                          ? tr('PB-Selbstcheck (Technik-Modus)', 'PB Self-Check (Technique Mode)')
                          : `${tr('Referenz Runde', 'Reference Lap')} #${comparison.reference_lap.lap_number}`}
                      </div>
                      <div className="text-xl font-bold font-mono tabular-nums text-amber-300 mt-0.5">
                        {formatLapTime(comparison.reference_lap.lap_time_s)}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {isSelfCheck
                          ? tr('Prüft absolutes Coasting, Trail-Braking & ABS/TC', 'Checks absolute coasting, trail-braking & ABS/TC')
                          : comparison.session.car_model}
                      </div>
                    </div>

                    <div className="bg-carbon-950/70 border border-carbon-800 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        {tr('Gesamt-Delta', 'Total Delta')}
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

                    <div className="bg-carbon-950/70 border border-carbon-800 rounded-lg p-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        {isSelfCheck
                          ? tr('Technik-Potenzial', 'Technique Potential')
                          : tr('Top Hebel (Klick zum Zoomen)', 'Top Gains (Click to Zoom)')}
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
                            className={`px-2.5 py-1 rounded-md text-xs font-semibold border transition ${
                              selectedCorner?.corner_index === c.corner_index
                                ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400'
                                : 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-cyan-400/70'
                            }`}
                          >
                            {c.name}{' '}
                            {!isSelfCheck && (
                              <span className="font-mono text-rose-400">
                                ({c.time_loss_s > 0 ? '+' : ''}
                                {c.time_loss_s.toFixed(2)}s)
                              </span>
                            )}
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
                          {tr('Sektoren', 'Sectors')}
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
                                  ? `${tr('Sektor', 'Sector')} ${sec.sector} • Session-Best: ${sec.best_s.toFixed(3)}s${
                                      sec.ref_s !== null ? ` • Ref: ${sec.ref_s.toFixed(3)}s` : ''
                                    }`
                                  : `${tr('Sektor', 'Sector')} ${sec.sector}`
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
                                  (−{comparison.sector_summary.theoretical_gain_s.toFixed(2)}s {tr('Potenzial', 'potential')})
                                </span>
                              )}
                          </div>
                        )}

                        <span className="text-[10px] font-sans text-slate-500">
                          {comparison.sector_summary.sectors_source === 'trace'
                            ? tr('2m-Trace Sektoren', '2m Trace Sectors')
                            : tr('Sim-Sektoren', 'Sim Sectors')}
                        </span>
                      </div>
                    )}

                    {comparison.lap.incident_tag && (
                      <div className="inline-flex items-center gap-1.5 text-[11px] font-medium text-amber-300">
                        <span className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" />
                        {comparison.lap.incident_detail || `${tr('Vorfall erkannt', 'Incident detected')}: ${comparison.lap.incident_tag}`}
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
                      {tr(
                        `Strecke, Kurven (${comparison.corners.length}) & Geraden (${comparison.straights?.length ?? 0})`,
                        `Track, Corners (${comparison.corners.length}) & Straights (${comparison.straights?.length ?? 0})`
                      )}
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
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-200 border border-carbon-600 hover:border-cyan-400/70 transition"
                        title={tr('2D-Streckenkarte separat ein- oder ausblenden', 'Toggle 2D track map visibility')}
                      >
                        <Map className="w-3 h-3 text-slate-400" />
                        <span>{tr('Karte', 'Map')}</span>
                        <span
                          className={`px-1.5 py-0.2 rounded font-mono text-[10px] font-bold ${
                            panels.showTrackMap
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-carbon-950 text-slate-400'
                          }`}
                        >
                          {panels.showTrackMap ? tr('AN', 'ON') : tr('AUS', 'OFF')}
                        </span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => togglePanel('trackSectionCollapsed')}
                      title={
                        panels.trackSectionCollapsed
                          ? tr('Strecke & Kurven-Analyse aufklappen', 'Expand track & corner analysis')
                          : tr('Strecke & Kurven-Analyse komplett einklappen', 'Collapse track & corner analysis')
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
                  <div className="grid grid-cols-1 2xl:grid-cols-12 gap-2.5 mt-2 items-stretch">
                    {panels.showTrackMap && (
                      <div className="2xl:col-span-4">
                        <TrackMap2D
                          traces={comparison.traces}
                          corners={comparison.corners}
                          selectedCornerIndex={selectedCorner?.corner_index ?? null}
                          hoverDistM={hoverDistM}
                          onSelectCorner={setSelectedCorner}
                        />
                      </div>
                    )}
                    <div className={panels.showTrackMap ? '2xl:col-span-8' : '2xl:col-span-12'}>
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
                lapLabel={`${tr('Runde', 'Lap')} #${comparison.lap.lap_number}`}
                refLabel={`Ref #${comparison.reference_lap.lap_number}`}
                collapsed={panels.telemetryCollapsed}
                onToggleCollapse={() => togglePanel('telemetryCollapsed')}
                onHoverDist={setHoverDistM}
              />
            </>
          )}
        </main>

        {/* Desktop Docked Right Sidebar (KI-Coach) */}
        {isDesktop && comparison && (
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
                title={tr('KI-Renningenieur ausschieben', 'Expand AI Race Engineer')}
                className="w-8 h-full border-l border-carbon-700 bg-carbon-900 hover:bg-carbon-800 flex flex-col items-center pt-3 gap-3 text-slate-400 hover:text-cyan-300 transition"
              >
                <PanelRightOpen className="w-4 h-4 shrink-0" />
                <span
                  className="text-[10px] font-bold tracking-widest uppercase"
                  style={{ writingMode: 'vertical-rl' }}
                >
                  {tr('KI-Coach', 'AI Coach')}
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
          onOpenSetupWizard={() => setShowSetupWizard(true)}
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
          onSelectReference={(lapId) => {
            setReferenceLapId(lapId)
            if (lapId === null) setReferenceMode('session_best')
          }}
          onChanged={async (selectLapId) => {
            await loadSessionsAndRefs()
            if (selectLapId) setReferenceLapId(selectLapId)
          }}
          onClearPromoteTarget={() => setPromoteLapTarget(null)}
        />
      )}

      {/* First-Run Setup Wizard (automatic on fresh installation, or re-opened via Expert Settings) */}
      {showFirstRunWizard && (
        <SetupWizardModal
          allowClose={!auth?.setup_required}
          initialAuth={auth}
          onClose={auth?.setup_required ? undefined : () => setShowSetupWizard(false)}
          onCompleted={async () => {
            setShowSetupWizard(false)
            await handleAuthChanged()
            await handleSettingsSaved()
          }}
        />
      )}

      {/* Login Modal (mandatory lock-screen when public spectator is off, or on-demand) */}
      {!showFirstRunWizard && (isLocked || showLoginModal) && (
        <LoginModal
          mandatory={isLocked}
          onClose={isLocked ? undefined : () => setShowLoginModal(false)}
          onLoggedIn={handleAuthChanged}
        />
      )}

      {/* Large 2x2 Simulator Switcher Overlay (switches SimHub + pre-selects Session Picker filter) */}
      {showGameSwitcher && canEdit && (
        <GameSwitcherModal
          live={live}
          currentFilterGame={gameFilter}
          onClose={() => setShowGameSwitcher(false)}
          onSwitched={(gameId, message, ok) => {
            setGameFilter(gameId)
            setTrackFilter('')
            setCarFilter('')
            if (ok) {
              setLive((prev) => (prev ? { ...prev, simhub_active_game: gameId, simhub_running: true } : prev))
            }
            setWheelToast({ kind: ok ? 'simhub_switch' : 'simhub_switch_err', message })
            window.setTimeout(() => setWheelToast(null), 4000)
          }}
        />
      )}

      {/* Contextual Action Toast (Simulator Switch, Reference Unload & SimHub Wheel Commands) */}
      {wheelToast && (
        <div className="fixed bottom-20 md:bottom-4 right-3 sm:right-4 left-3 sm:left-auto z-50 sm:max-w-sm bg-carbon-900/95 border border-cyan-400/60 shadow-2xl rounded-xl px-4 py-3 flex items-center gap-3 backdrop-blur">
          <div
            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
              wheelToast.kind === 'confirm_pit_stop' ||
              wheelToast.kind === 'pit_exit_reset' ||
              wheelToast.kind === 'simhub_switch'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                : wheelToast.kind === 'simhub_switch_err'
                  ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                  : wheelToast.kind === 'request_strategy_update' || wheelToast.kind === 'ref_unloaded'
                    ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                    : 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
            }`}
          >
            {wheelToast.kind === 'simhub_switch' || wheelToast.kind === 'simhub_switch_err' ? (
              <Gamepad2 className="w-4 h-4" />
            ) : wheelToast.kind === 'ref_unloaded' ? (
              <RotateCcw className="w-4 h-4" />
            ) : wheelToast.kind === 'confirm_pit_stop' || wheelToast.kind === 'pit_exit_reset' ? (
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
              {wheelToast.kind === 'simhub_switch' || wheelToast.kind === 'simhub_switch_err'
                ? tr('Simulator-Wechsel', 'Simulator Switch')
                : wheelToast.kind === 'ref_unloaded'
                  ? tr('Referenzrunde', 'Reference Lap')
                  : tr('SimHub Lenkrad-Befehl', 'SimHub Wheel Command')}
            </div>
            <div className="text-xs font-semibold text-slate-100 mt-0.5">
              {wheelToast.message}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setWheelToast(null)}
            className="text-slate-400 hover:text-slate-200 p-1 shrink-0"
            title={tr('Schließen', 'Close')}
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {/* Hidden Live Browser Pit-Radio Audio Player (Priority Queue) */}
        </>
      )}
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
