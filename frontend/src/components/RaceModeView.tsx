import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  CloudRain,
  Droplets,
  Flag,
  Fuel,
  Gauge,
  Loader2,
  Play,
  Radio,
  Send,
  ShieldAlert,
  Sparkles,
  Timer,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react'
import { api, getAuthToken } from '../api'
import { useI18n } from '../i18n'
import type { RaceConfig, RaceStrategyState, TacticalPlanResponse } from '../types'
import { RacePreflightModal } from './RacePreflightModal'

interface Props {
  geminiConfigured: boolean
  canEdit: boolean
  activeRigDriver: string
  activeSimGame?: string
  radioEnabled: boolean
  radioMutedByWheel: boolean
  onToggleRadio?: () => void
  onOpenDriverSwitcher?: () => void
}

function formatClock(sec: number): string {
  if (!sec || sec <= 0) return '—'
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = Math.floor(sec % 60)
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function getFlagStyle(flag: string, isDe: boolean): { label: string; cls: string } {
  const styles: Record<string, { label: string; cls: string }> = {
    FCY: { label: 'FULL COURSE YELLOW', cls: 'bg-amber-500 text-black animate-pulse' },
    YELLOW: { label: isDe ? 'GELBE FLAGGE' : 'YELLOW FLAG', cls: 'bg-yellow-400 text-black animate-pulse' },
    BLUE: {
      label: isDe ? 'BLAUE FLAGGE — SCHNELLERES AUTO' : 'BLUE FLAG — FASTER CAR',
      cls: 'bg-blue-500 text-white animate-pulse',
    },
    WHITE: { label: isDe ? 'WEISSE FLAGGE (LETZTE RUNDE)' : 'WHITE FLAG (FINAL LAP)', cls: 'bg-slate-100 text-black' },
    BLACK: { label: isDe ? 'SCHWARZE FLAGGE / STRAFE' : 'BLACK FLAG / PENALTY', cls: 'bg-rose-600 text-white animate-pulse' },
    CHECKERED: { label: isDe ? 'ZIELFLAGGE' : 'CHECKERED FLAG', cls: 'bg-emerald-500 text-black' },
    GREEN: {
      label: isDe ? 'GRÜN — FREIE FAHRT' : 'GREEN — TRACK CLEAR',
      cls: 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40',
    },
  }
  return styles[flag] || styles.GREEN
}

const TACTICAL_PRESETS_DE = [
  { label: 'Optimale Strategie (Plan A/B/C)', note: '' },
  { label: 'Undercut gegen Vordermann?', note: 'Lohnt sich ein Undercut gegen den Vordermann oder eher Overcut?' },
  { label: 'Safety Car / FCY jetzt!', note: 'Gerade wurde Full Course Yellow / Safety Car ausgelöst — sofort rein oder draußen bleiben?' },
  { label: 'Regen droht in ~5 Runden', note: 'In ca. 5 Runden könnte Regen einsetzen — wie passe ich Stopp & Reifen an?' },
  { label: 'Fuel-Save ohne Stopp?', note: 'Kann ich mit Lift & Coast einen Boxenstopp sparen und lohnt sich das zeitlich?' },
]

const TACTICAL_PRESETS_EN = [
  { label: 'Optimal Strategy (Plan A/B/C)', note: '' },
  { label: 'Undercut car ahead?', note: 'Is an undercut against the car ahead better, or should we overcut?' },
  { label: 'Safety Car / FCY now!', note: 'Full Course Yellow / Safety Car was just deployed — box immediately or stay out?' },
  { label: 'Rain expected in ~5 laps', note: 'Rain could arrive in about 5 laps — how should we adapt our pit stop & tyres?' },
  { label: 'Fuel save to skip stop?', note: 'Can I skip a pit stop with lift & coast, and is it faster overall?' },
]

export const RaceModeView: React.FC<Props> = ({
  geminiConfigured,
  canEdit,
  activeRigDriver,
  activeSimGame = '',
  radioEnabled,
  radioMutedByWheel,
  onToggleRadio,
  onOpenDriverSwitcher,
}) => {
  const { lang, isDe, tr } = useI18n()
  const tacticalPresets = isDe ? TACTICAL_PRESETS_DE : TACTICAL_PRESETS_EN
  const [state, setState] = useState<RaceStrategyState | null>(null)
  const [showPreflight, setShowPreflight] = useState(false)
  const preflightInitDoneRef = useRef(false)
  const reopenedAfterFinishRef = useRef(false)
  const [simulating, setSimulating] = useState<string | null>(null)
  const [togglingPitConfirm, setTogglingPitConfirm] = useState(false)
  const [demoAudioUrl, setDemoAudioUrl] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement>(null)

  const [tacticalPlan, setTacticalPlan] = useState<TacticalPlanResponse | null>(null)
  const [loadingTactics, setLoadingTactics] = useState(false)
  const [recomputingTactics, setRecomputingTactics] = useState(false)
  const [tacticNote, setTacticNote] = useState('')
  const [showManualTactics, setShowManualTactics] = useState(false)
  const tacticAudioRef = useRef<HTMLAudioElement>(null)

  // Always prefer live hands-free auto-updated plan pushed via WebSocket
  const activeTacticalPlan = state?.latest_tactical_plan ?? tacticalPlan

  useEffect(() => {
    api.getRaceState().then(setState).catch(() => {})

    let ws: WebSocket | null = null
    let closed = false
    let retryTimer: number | null = null

    const connect = () => {
      if (closed) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const token = getAuthToken()
      const params = new URLSearchParams()
      if (token) params.set('token', token)
      params.set('lang', lang)
      ws = new WebSocket(`${proto}//${window.location.host}/api/ws/race?${params.toString()}`)
      ws.onmessage = (ev) => {
        try {
          setState(JSON.parse(ev.data) as RaceStrategyState)
        } catch {
          // ignore
        }
      }
      ws.onclose = () => {
        if (!closed) retryTimer = window.setTimeout(connect, 2000)
      }
      ws.onerror = () => ws?.close()
    }
    connect()

    return () => {
      closed = true
      if (retryTimer !== null) window.clearTimeout(retryTimer)
      ws?.close()
    }
  }, [lang])

  // Ensure backend is switched to 'race' whenever a Driver opens RaceModeView
  useEffect(() => {
    if (canEdit && state && state.active_mode !== 'race') {
      api.updateRaceConfig({ mode: 'race' }).then(setState).catch(() => {})
    }
  }, [canEdit, state?.active_mode])

  // Show Pre-Race Preflight overlay initially when entering Race Mode (unless a race is already actively underway)
  useEffect(() => {
    if (!canEdit || !state || preflightInitDoneRef.current) return
    preflightInitDoneRef.current = true
    const activelyRacing = Boolean(state.simhub_connected && state.current_lap >= 1 && !state.race_finished)
    if (!activelyRacing) {
      setShowPreflight(true)
    }
  }, [canEdit, state])

  // Auto re-open Pre-Race Preflight 2 minutes (120s) after race finish so the next race is always configured cleanly
  useEffect(() => {
    if (!canEdit || !state) return
    if (!state.race_finished) {
      reopenedAfterFinishRef.current = false
      return
    }
    const ago = state.race_finished_ago_s ?? 0
    if (ago >= 120 && !reopenedAfterFinishRef.current) {
      reopenedAfterFinishRef.current = true
      setShowPreflight(true)
    }
  }, [canEdit, state?.race_finished, state?.race_finished_ago_s])

  const handlePreflightConfirm = async (
    selectedGame: 'GranTurismo7' | 'AssettoCorsaCompetizione' | 'IRacing' | 'LeMansUltimate',
    patch: Partial<RaceConfig>
  ) => {
    const currentGame = (activeSimGame || state?.game || '').toLowerCase()
    if (!currentGame.includes(selectedGame.toLowerCase())) {
      try {
        await api.switchSimHubGame(selectedGame)
      } catch {
        // SimHub may not be running locally (e.g. GT7 Direct / Docker) — continue saving race config
      }
    }
    await updateCfg(patch)
    setShowPreflight(false)
  }

  const updateCfg = async (patch: Partial<RaceConfig> & { pit_stops_completed?: number }) => {
    const triggersRecalc = Boolean(
      patch.mandatory_pit_stops !== undefined ||
        patch.mandatory_tyre_change !== undefined ||
        patch.pit_stops_completed !== undefined ||
        patch.distance_override_mode !== undefined ||
        patch.distance_override_value !== undefined ||
        patch.pit_stop_loss_s !== undefined ||
        patch.safety_margin_laps !== undefined ||
        patch.weather_override !== undefined ||
        patch.tyre_compound_override !== undefined
    )
    if (triggersRecalc) setRecomputingTactics(true)
    try {
      const next = await api.updateRaceConfig(patch)
      setState(next)
    } finally {
      if (triggersRecalc) setRecomputingTactics(false)
    }
  }

  const handleTogglePitConfirm = async () => {
    if (!state || togglingPitConfirm) return
    setTogglingPitConfirm(true)
    try {
      const res = await api.setPitConfirm(!state.pit_confirmed, geminiConfigured)
      setState(res.state)
      if (res.audio_url) {
        setDemoAudioUrl(res.audio_url)
        setTimeout(() => {
          if (audioRef.current) {
            audioRef.current.load()
            audioRef.current.play().catch(() => {})
          }
        }, 120)
      }
    } finally {
      setTogglingPitConfirm(false)
    }
  }

  const runSimulation = async (scenario: string, withAudio: boolean) => {
    setSimulating(scenario)
    try {
      const res = await api.simulateRaceScenario(scenario, withAudio && geminiConfigured)
      setState(res.state)
      if (res.audio_url) {
        setDemoAudioUrl(res.audio_url)
        setTimeout(() => {
          if (audioRef.current) {
            audioRef.current.load()
            audioRef.current.play().catch(() => {})
          }
        }, 120)
      }
    } finally {
      setSimulating(null)
    }
  }

  const runTacticalAdvisor = async (note: string, withAudio = false) => {
    setLoadingTactics(true)
    try {
      const plan = await api.generateTacticalPlans(note, withAudio && geminiConfigured)
      setTacticalPlan(plan)
      if (plan.audio_url) {
        setTimeout(() => {
          if (tacticAudioRef.current) {
            tacticAudioRef.current.load()
            tacticAudioRef.current.play().catch(() => {})
          }
        }, 120)
      }
    } finally {
      setLoadingTactics(false)
    }
  }

  if (!state) {
    return (
      <div className="p-8 text-center text-sm text-slate-400">
        {tr('Lade Rennmodus & Pitwall-Strategie...', 'Loading Race Mode & Pitwall Strategy...')}
      </div>
    )
  }

  const primaryFlag = state.active_flags[0] || 'GREEN'
  const flagInfo = getFlagStyle(primaryFlag, isDe)
  const fuelPct = state.max_fuel_l > 0 ? Math.min(100, (state.fuel_l / state.max_fuel_l) * 100) : 0

  const fuelBannerStyle =
    state.fuel_status === 'box_now'
      ? 'bg-rose-500/20 border-rose-500 text-rose-200'
      : state.fuel_status === 'fuel_save'
        ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
        : state.fuel_status === 'pit_soon'
          ? 'bg-amber-500/20 border-amber-400 text-amber-200'
          : state.fuel_status === 'ok'
            ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200'
            : 'bg-carbon-800 border-carbon-700 text-slate-300'

  return (
    <div className="p-2.5 sm:p-4 space-y-3 sm:space-y-4 max-w-[1600px] mx-auto pb-8">
      <RacePreflightModal
        open={showPreflight && canEdit}
        activeGame={activeSimGame || state.game || ''}
        config={state.config}
        simhubConnected={state.simhub_connected}
        radioEnabled={radioEnabled}
        onConfirm={handlePreflightConfirm}
        onDismiss={() => setShowPreflight(false)}
      />

      {/* Loud Guardrail Banner if Backend is still in Practice/Coaching Mode (zero silent surprises!) */}
      {state.active_mode !== 'race' && (
        <div className="bg-rose-500/20 border-2 border-rose-500 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <ShieldAlert className="w-6 h-6 text-rose-300 shrink-0" />
            <div>
              <div className="text-xs font-extrabold uppercase tracking-wider text-rose-200">
                {tr(
                  'ACHTUNG: Backend läuft noch im Trainings-/Coach-Modus!',
                  'WARNING: Backend is still in Practice / Coaching Mode!'
                )}
              </div>
              <div className="text-xs text-rose-100 mt-0.5">
                {canEdit
                  ? tr(
                      'Aktuell laufen Fahrtechnik-Tipps statt Sprit- & Boxenstrategie-Funk.',
                      'Currently running driving-technique coaching instead of fuel & pitwall strategy radio.'
                    )
                  : tr(
                      'Du bist als Beobachter (nicht angemeldet) aktiv — bitte oben rechts als Fahrer anmelden, damit der Rennmodus-Funk aktiviert wird.',
                      'You are viewing as a spectator (signed out) — please sign in as a driver to activate Race Mode radio.'
                    )}
              </div>
            </div>
          </div>
          {canEdit && (
            <button
              type="button"
              onClick={() => updateCfg({ mode: 'race' })}
              className="px-3 py-1.5 rounded-lg text-xs font-extrabold bg-rose-500 text-white hover:bg-rose-400 transition shrink-0"
            >
              {tr('Rennmodus jetzt aktivieren', 'Activate Race Mode Now')}
            </button>
          )}
        </div>
      )}

      {/* Top Race Banner: Flag + Position + Remaining Distance + Pit Limit + Prominent Pit Confirm */}
      <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-3 sm:p-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 sm:gap-3">
          <div className={`px-3 py-1.5 rounded-lg text-xs font-extrabold tracking-wide flex items-center gap-1.5 ${flagInfo.cls}`}>
            <Flag className="w-4 h-4 shrink-0" />
            {flagInfo.label}
          </div>

          {state.active_mode !== 'race' ? (
            <span className="px-2 py-1 rounded text-[10px] font-extrabold uppercase tracking-wider border bg-rose-500/20 text-rose-300 border-rose-500/50">
              {tr('TRAININGS-MODUS', 'PRACTICE MODE')}
            </span>
          ) : (
            <button
              type="button"
              disabled={!canEdit || !onToggleRadio}
              onClick={() => canEdit && onToggleRadio?.()}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-extrabold uppercase tracking-wider border transition ${
                !radioEnabled
                  ? 'bg-carbon-800 text-slate-400 border-carbon-600 hover:border-cyan-400/70 hover:text-slate-200'
                  : radioMutedByWheel
                    ? 'bg-amber-500/15 text-amber-300 border-amber-500/45 hover:border-amber-400'
                    : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/45 hover:border-emerald-400'
              } disabled:cursor-default`}
              title={
                !radioEnabled
                  ? tr(
                      'Boxenfunk ist AUS (Master-Schalter) — klicken zum Einschalten',
                      'Pit radio is OFF (master switch) — click to enable'
                    )
                  : radioMutedByWheel
                    ? tr(
                        'Am Lenkrad stummgeschaltet (ToggleRadioMute) — klicken um Master-Schalter auszuschalten',
                        'Muted on steering wheel (ToggleRadioMute) — click to toggle master switch'
                      )
                    : tr(
                        'Renn-Funk ist EIN — klicken zum Ausschalten (synchron mit Menü)',
                        'Race radio is ON — click to turn OFF (synced with Menu)'
                      )
              }
            >
              {radioEnabled && !radioMutedByWheel ? (
                <Radio className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <VolumeX className="w-3.5 h-3.5 shrink-0" />
              )}
              <span>
                {!radioEnabled
                  ? tr('RENN-FUNK: AUS', 'RACE RADIO: OFF')
                  : radioMutedByWheel
                    ? tr('RENN-FUNK: MUTE (LENKRAD)', 'RACE RADIO: MUTED (WHEEL)')
                    : tr('RENN-FUNK: EIN', 'RACE RADIO: ON')}
              </span>
            </button>
          )}

          {canEdit && (
            <button
              type="button"
              onClick={() => setShowPreflight(true)}
              title={tr('Pre-Race Preflight erneut öffnen', 'Re-open Pre-Race Preflight')}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-bold uppercase tracking-wider border bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70 transition"
            >
              <ClipboardCheck className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
              <span>Preflight</span>
            </button>
          )}

          <div className="text-xs min-w-0">
            <div className="font-bold text-slate-100 truncate">
              {state.track_name || tr('Rennmodus Standby', 'Race Mode Standby')} {state.car_model ? `• ${state.car_model}` : ''}
            </div>
            <div className="text-[11px] text-slate-400">
              {state.is_simulated_demo
                ? tr('Simuliertes Demo-Rennen (zum Testen)', 'Simulated demo race (for testing)')
                : state.simhub_connected
                  ? `${state.game} • ${state.session_type || 'Live'}`
                  : state.track_name
                    ? tr(`${state.game} • Pausiert (letzter Live-Stand eingefroren)`, `${state.game} • Paused (last live state held)`)
                    : tr(
                        'Wartet auf SimHub Live-Daten (oder unten Demo-Szenario testen)',
                        'Waiting for live telemetry (or test a demo scenario below)'
                      )}
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2 sm:gap-2.5 font-mono tabular-nums">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 flex-1 sm:flex-initial">
            <button
              type="button"
              disabled={!canEdit || !onOpenDriverSwitcher}
              onClick={() => onOpenDriverSwitcher?.()}
              title={
                canEdit
                  ? tr('Tippen für schnellen Fahrerwechsel', 'Tap for quick driver swap')
                  : tr('Aktueller Stint-Fahrer', 'Current stint driver')
              }
              className={`px-2.5 py-1.5 rounded-lg border text-center transition ${
                canEdit && onOpenDriverSwitcher
                  ? 'bg-carbon-800 border-carbon-600 hover:border-cyan-400 cursor-pointer shadow-sm'
                  : 'bg-carbon-950 border-carbon-800 cursor-default'
              }`}
            >
              <div className="text-[9px] uppercase text-slate-400">
                {tr('Stint-Fahrer', 'Stint Driver')} {canEdit ? '▾' : ''}
              </div>
              <div
                className={`text-sm font-bold font-sans truncate ${
                  activeRigDriver ? 'text-slate-100' : 'text-amber-300'
                }`}
              >
                {activeRigDriver || tr('Keiner', 'None')}
              </div>
            </button>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-800 text-center">
              <div className="text-[9px] uppercase text-slate-500">Position</div>
              <div className="text-sm font-bold text-slate-100">
                {state.position > 0 ? `P${state.position}` : '—'}
                {state.opponents_count > 0 && <span className="text-slate-500 text-xs">/{state.opponents_count}</span>}
              </div>
            </div>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-800 text-center">
              <div className="text-[9px] uppercase text-slate-500 flex items-center gap-1 justify-center">
                <Timer className="w-3 h-3" /> {tr('Rest', 'Left')}
              </div>
              <div className="text-sm font-bold text-slate-100">
                {state.session_time_left_s > 0 ? formatClock(state.session_time_left_s) : '—'}
                {state.laps_remaining_in_race !== null && (
                  <span className="text-slate-400 ml-1 text-xs">
                    ~{Math.round(state.laps_remaining_in_race)}{tr('R', 'L')}
                  </span>
                )}
              </div>
            </div>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-800 text-center">
              <div className="text-[9px] uppercase text-slate-500">Pit-Limit</div>
              <div className="text-sm font-bold text-slate-100">
                {state.pit_speed_limit_kmh ? `${state.pit_speed_limit_kmh.toFixed(0)} km/h` : '60 / 80'}
              </div>
            </div>
          </div>

          {canEdit && (
            <button
              type="button"
              disabled={togglingPitConfirm}
              onClick={handleTogglePitConfirm}
              title={tr(
                'Boxenstopp für diese Runde bestätigen (oder per Lenkrad-Action CoachBridgePlugin.ConfirmPitStop)',
                'Confirm pit stop for this lap (or bind wheel action CoachBridgePlugin.ConfirmPitStop)'
              )}
              className={`w-full sm:w-auto px-4 py-3 sm:py-2.5 rounded-xl sm:rounded-lg text-sm sm:text-xs font-extrabold tracking-wide border transition flex items-center justify-center gap-2 disabled:opacity-50 ${
                state.pit_confirmed
                  ? 'bg-emerald-500 text-black border-emerald-400 hover:bg-emerald-400 shadow-lg shadow-emerald-500/20'
                  : 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-emerald-400 hover:text-emerald-300'
              }`}
            >
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              {state.pit_confirmed ? tr('BOX BESTÄTIGT (Stay Out)', 'PIT CONFIRMED (Stay Out)') : 'Pit Confirm'}
            </button>
          )}
        </div>
      </div>

      {/* Prominent Pit Confirmed Banner (visible to Driver & LAN Spectators) */}
      {state.pit_confirmed && (
        <div className="bg-emerald-500/15 border-2 border-emerald-400 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-emerald-500 text-black flex items-center justify-center shrink-0">
              <CheckCircle2 className="w-5 h-5" />
            </div>
            <div>
              <div className="text-xs font-extrabold uppercase tracking-wider text-emerald-300">
                {tr(
                  'BOX BESTÄTIGT — CREW BEREIT (Auto-Reset bei Boxenausfahrt)',
                  'PIT CONFIRMED — CREW READY (Auto-resets on pit exit)'
                )}
              </div>
              <div className="text-sm font-semibold text-slate-100 mt-0.5">
                {state.pit_confirm_checklist || tr('Boxenstopp für diese Runde bestätigt.', 'Pit stop confirmed for this lap.')}
              </div>
            </div>
          </div>
          <span className="text-[11px] font-mono text-emerald-300/90">
            {tr('Weitere BOX-NOW-Meldungen pausiert', 'Repeat BOX-NOW calls paused')}
          </span>
        </div>
      )}

      {/* Main 3 Pitwall Cards */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* Card 1: Fuel & Pitstop Strategy */}
        <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col justify-between space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Fuel className="w-4 h-4 text-cyan-400" />
              {tr('Sprit & Boxenstopp', 'Fuel & Pit Stop')}
            </h2>
            <span className="text-[10px] font-mono text-slate-400">
              {tr('Reserve', 'Margin')}: +{state.config.safety_margin_laps.toFixed(1)} {tr('R', 'L')}
            </span>
          </div>

          <div className={`p-3 rounded-lg border text-xs font-semibold ${fuelBannerStyle}`}>
            {state.pit_recommendation}
          </div>

          <div className="grid grid-cols-2 gap-2.5 font-mono tabular-nums">
            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">{tr('Aktuell im Tank', 'Fuel On Board')}</div>
              <div className="text-xl font-bold text-cyan-300">
                {state.fuel_l.toFixed(1)} <span className="text-xs font-normal text-slate-400">L</span>
              </div>
              <div className="mt-1.5 w-full h-1.5 bg-carbon-800 rounded overflow-hidden">
                <div className="h-full bg-cyan-400" style={{ width: `${fuelPct}%` }} />
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">{tr('Reichweite', 'Fuel Range')}</div>
              <div className="text-xl font-bold text-slate-100">
                {state.fuel_per_lap_l > 0.05 ? state.fuel_laps_remaining.toFixed(1) : '—'}{' '}
                <span className="text-xs font-normal text-slate-400">{tr('Runden', 'Laps')}</span>
              </div>
              <div className="text-[10px] text-slate-400 mt-1">
                {state.fuel_per_lap_l > 0.05
                  ? `Ø ${state.fuel_per_lap_l.toFixed(2)} ${tr('L / Runde', 'L / lap')}${state.fuel_burn_source === 'live_est' ? ' (Live)' : ''}`
                  : tr('Verbrauch wird ermittelt...', 'Measuring burn rate...')}
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">{tr('Nachtanken beim Stopp', 'Refuel Required')}</div>
              <div className="text-xl font-bold text-amber-300">
                {state.refuel_required_l > 0 ? `+${state.refuel_required_l.toFixed(1)} L` : '0.0 L'}
              </div>
              <div className="text-[10px] text-slate-400 mt-0.5">
                {tr('Stopps offen', 'Stops left')}: {state.pit_stops_remaining}
                {(state.config.mandatory_pit_stops ?? 0) > 0 && (
                  <span className="text-amber-300 ml-1">
                    ({tr('Pflicht', 'Mandatory')}: {state.pit_stops_completed ?? 0}/{state.config.mandatory_pit_stops})
                  </span>
                )}
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">{tr('Boxenfenster in', 'Pit Window In')}</div>
              <div className="text-xl font-bold text-slate-100">
                {state.pit_window_laps_left !== null
                  ? `${state.pit_window_laps_left.toFixed(1)} ${tr('R', 'L')}`
                  : '—'}
              </div>
              <div className="text-[10px] text-slate-400 mt-0.5">
                {tr('Quelle', 'Source')}: {state.distance_source.replace('_', ' ')}
              </div>
            </div>
          </div>

          {state.fuel_save_possible && (
            <div className="p-2.5 rounded-lg bg-cyan-500/15 border border-cyan-400/60 text-xs text-cyan-100 space-y-1">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 text-cyan-300" />
                <span>
                  <strong>
                    {(state.fuel_save_target_stops ?? 0) === 0
                      ? tr('Spritsparen spart Extra-Stopp', 'Fuel save skips extra stop')
                      : tr(
                          `Früh sparen: ${state.fuel_save_target_stops} statt ${(state.fuel_save_target_stops ?? 0) + 1} Stopps`,
                          `Early save: ${state.fuel_save_target_stops} vs ${(state.fuel_save_target_stops ?? 0) + 1} stops`
                        )}
                    :
                  </strong>{' '}
                  {tr('Ziel', 'Target')}{' '}
                  <strong className="font-mono text-cyan-300">
                    {(state.fuel_target_per_lap_l ?? 0).toFixed(1)} {tr('L/Runde', 'L/lap')}
                  </strong>{' '}
                  (−{(state.fuel_save_per_lap_l ?? 0).toFixed(1)} L / −{(state.fuel_save_pct ?? 0).toFixed(0)}%) →{' '}
                  <strong className="text-emerald-300 font-mono">
                    +{(state.fuel_save_net_gain_s ?? 0).toFixed(0)}s {tr('netto', 'net')}
                  </strong>{' '}
                  {tr(
                    `gegenüber ${(state.config.pit_stop_loss_s ?? 25).toFixed(0)}s Boxenstopp!`,
                    `vs ${(state.config.pit_stop_loss_s ?? 25).toFixed(0)}s pit stop!`
                  )}
                </span>
              </div>
              <div className="pl-6 text-[10px] text-cyan-200/80 font-mono">
                {tr('Pace-Modell', 'Pace model')}:{' '}
                {state.fuel_save_model_source === 'telemetry'
                  ? tr(
                      `Aus Telemetrie gelernt (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} saubere Runden)`,
                      `Learned from telemetry (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} clean laps)`
                    )
                  : state.fuel_save_model_source === 'blended'
                    ? tr(
                        `Teil-kalibriert (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} Runden)`,
                        `Blended calibration (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} laps)`
                      )
                    : tr(
                        `Faustformel (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(2)} s/% • lernt ab 4 variierenden Runden)`,
                        `Heuristic (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(2)} s/% • auto-calibrates after 4 varying laps)`
                      )}
              </div>
              {state.live_lap_fuel_projected_l != null && state.fuel_corridor_status && state.fuel_corridor_status !== 'inactive' && (
                <div
                  className={`ml-6 mt-1 px-2 py-1 rounded border text-[11px] font-mono flex items-center justify-between gap-2 ${
                    state.fuel_corridor_status === 'over'
                      ? 'bg-rose-500/20 border-rose-400/60 text-rose-200'
                      : state.fuel_corridor_status === 'under'
                        ? 'bg-amber-500/15 border-amber-400/50 text-amber-200'
                        : 'bg-emerald-500/15 border-emerald-400/50 text-emerald-200'
                  }`}
                >
                  <span>
                    {tr('Live-Hochrechnung', 'Live projection')}:{' '}
                    <strong>
                      {state.live_lap_fuel_projected_l.toFixed(1)} {tr('L/R', 'L/lap')}
                    </strong>{' '}
                    ({(state.fuel_corridor_delta_l ?? 0) > 0 ? '+' : ''}
                    {(state.fuel_corridor_delta_l ?? 0).toFixed(1)} L)
                  </span>
                  <span className="font-bold uppercase text-[10px]">
                    {state.fuel_corridor_status === 'over'
                      ? tr('ZU HOCH — MEHR SPAREN', 'OVER — SAVE MORE')
                      : state.fuel_corridor_status === 'under'
                        ? tr('UNTER ZIEL — LUFT FÜR TEMPO', 'UNDER — MARGIN TO PUSH')
                        : tr('IM KORRIDOR ✓', 'ON TARGET ✓')}
                  </span>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Card 2: Traffic Radar & Gaps Ahead / Behind */}
        <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col justify-between space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Gauge className="w-4 h-4 text-cyan-400" />
              {tr('Abstände & Verkehr', 'Gaps & Traffic')}
            </h2>
            <span className="text-[10px] text-slate-400">
              {tr('Live-Gaps & Trend/Runde', 'Live gaps & trend/lap')}
            </span>
          </div>

          {/* Car Ahead */}
          <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <ArrowUp className="w-3.5 h-3.5 text-emerald-400" /> {tr('Vordermann', 'Car Ahead')}
              </span>
              {state.car_ahead_class && (
                <span className="px-1.5 py-0.5 rounded bg-carbon-800 text-[10px] text-slate-300">
                  {state.car_ahead_class}
                </span>
              )}
            </div>
            <div className="flex items-baseline justify-between">
              <div className="text-sm font-bold text-slate-100 truncate">
                {state.car_ahead_pos > 0 ? `P${state.car_ahead_pos} ` : ''}
                {state.car_ahead_name || tr('Freie Strecke', 'Clean air')}
              </div>
              <div className="text-xl font-bold font-mono tabular-nums text-emerald-400">
                {state.gap_ahead_s !== null ? `+${state.gap_ahead_s.toFixed(2)}s` : '—'}
              </div>
            </div>
            {state.gap_ahead_trend_s !== null && (
              <div
                className={`text-[11px] font-mono ${
                  state.gap_ahead_trend_s < 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {state.gap_ahead_trend_s < 0
                  ? tr(
                      `▲ Du holst ${Math.abs(state.gap_ahead_trend_s).toFixed(2)}s pro Runde auf`,
                      `▲ Closing by ${Math.abs(state.gap_ahead_trend_s).toFixed(2)}s per lap`
                    )
                  : tr(
                      `▼ Abstand wächst um +${state.gap_ahead_trend_s.toFixed(2)}s/Runde`,
                      `▼ Gap opening by +${state.gap_ahead_trend_s.toFixed(2)}s/lap`
                    )}
              </div>
            )}
          </div>

          {/* Car Behind */}
          <div
            className={`p-3 rounded-lg border space-y-1.5 ${
              state.faster_car_behind
                ? 'bg-blue-500/15 border-blue-400'
                : 'bg-carbon-950 border-carbon-800'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <ArrowDown className="w-3.5 h-3.5 text-amber-400" /> {tr('Hintermann', 'Car Behind')}
              </span>
              <div className="flex items-center gap-1.5">
                {state.faster_car_behind && (
                  <span className="px-1.5 py-0.5 rounded bg-blue-500 text-white text-[10px] font-bold flex items-center gap-1">
                    <ShieldAlert className="w-3 h-3" /> {tr('SCHNELLERES AUTO', 'FASTER CAR')}
                  </span>
                )}
                {state.car_behind_class && (
                  <span className="px-1.5 py-0.5 rounded bg-carbon-800 text-[10px] text-slate-300">
                    {state.car_behind_class}
                  </span>
                )}
              </div>
            </div>
            <div className="flex items-baseline justify-between">
              <div className="text-sm font-bold text-slate-100 truncate">
                {state.car_behind_pos > 0 ? `P${state.car_behind_pos} ` : ''}
                {state.car_behind_name || tr('Niemand direkt dahinter', 'Clear behind')}
              </div>
              <div className="text-xl font-bold font-mono tabular-nums text-amber-300">
                {state.gap_behind_s !== null ? `-${state.gap_behind_s.toFixed(2)}s` : '—'}
              </div>
            </div>
            {state.gap_behind_trend_s !== null && (
              <div
                className={`text-[11px] font-mono ${
                  state.gap_behind_trend_s < 0 ? 'text-rose-400' : 'text-emerald-400'
                }`}
              >
                {state.gap_behind_trend_s < 0
                  ? tr(
                      `⚠ Kommt ${Math.abs(state.gap_behind_trend_s).toFixed(2)}s pro Runde näher`,
                      `⚠ Closing by ${Math.abs(state.gap_behind_trend_s).toFixed(2)}s per lap`
                    )
                  : tr(
                      `✓ Du setzt dich um +${state.gap_behind_trend_s.toFixed(2)}s/Runde ab`,
                      `✓ Pulling away by +${state.gap_behind_trend_s.toFixed(2)}s/lap`
                    )}
              </div>
            )}
          </div>

          <p className="text-[11px] text-slate-500">
            {tr(
              'Im Rennmodus gibt der Boxenfunk keine Fahrstil-Tipps, sondern meldet nur akute Flaggen/schnelle Autos sofort sowie Abstände & Strategie nach Zieldurchfahrt.',
              'In Race Mode pit radio gives zero driving-technique tips — only urgent flags/traffic immediately plus gaps & strategy after crossing the line.'
            )}
          </p>
        </div>

        {/* Card 3: 4-Wheel Tyre & Pressure Strategy */}
        <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col justify-between space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Wrench className="w-4 h-4 text-cyan-400" />
              {tr('Reifen- & Druckstrategie', 'Tyre & Pressure Strategy')}
            </h2>
            <span className="text-[10px] font-mono text-slate-400">
              {state.tyre_compound || 'Slicks'}
              {state.tyre_pressure_available !== false
                ? ` • ${tr('Ziel', 'Target')} ${state.config.target_tyre_psi.toFixed(1)} PSI`
                : ` • ${tr('nur Temperatur', 'temp only')}`}
            </span>
          </div>

          <div
            className={`p-2.5 rounded-lg border text-xs font-semibold ${
              state.change_tyres_recommended
                ? 'bg-amber-500/15 border-amber-400/50 text-amber-200'
                : state.tyre_wear_available === false
                  ? 'bg-carbon-800 border-carbon-700 text-slate-300'
                  : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
            }`}
          >
            {state.tyre_recommendation}
          </div>

          <div className="grid grid-cols-2 gap-2.5 font-mono tabular-nums">
            {(state.wheels.length
              ? state.wheels
              : [
                  { position: 'FL', temp_c: 0, pressure_psi: 0, pressure_delta_psi: 0, wear_pct: 0, status: 'ok' as const },
                  { position: 'FR', temp_c: 0, pressure_psi: 0, pressure_delta_psi: 0, wear_pct: 0, status: 'ok' as const },
                  { position: 'RL', temp_c: 0, pressure_psi: 0, pressure_delta_psi: 0, wear_pct: 0, status: 'ok' as const },
                  { position: 'RR', temp_c: 0, pressure_psi: 0, pressure_delta_psi: 0, wear_pct: 0, status: 'ok' as const },
                ]
            ).map((w) => {
              const border =
                w.status === 'hot' || w.status === 'worn'
                  ? 'border-rose-500/60 bg-rose-500/10'
                  : w.status === 'warm'
                    ? 'border-amber-400/50 bg-amber-500/5'
                    : 'border-carbon-800 bg-carbon-950'
              return (
                <div key={w.position} className={`p-2.5 rounded-lg border ${border}`}>
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-bold text-slate-300">{w.position}</span>
                    <span className="text-slate-400">
                      {state.tyre_wear_available === false
                        ? tr('Verschleiß n. v.', 'Wear N/A')
                        : w.wear_pct > 0
                          ? `${w.wear_pct.toFixed(0)}% ${tr('Rest', 'left')}`
                          : '—'}
                    </span>
                  </div>
                  <div className="mt-1 flex items-baseline justify-between">
                    <span className="text-base font-bold text-slate-100">
                      {w.temp_c > 0 ? `${w.temp_c.toFixed(0)}°C` : '—'}
                    </span>
                    {state.tyre_pressure_available !== false && (
                      <span className="text-xs text-cyan-300">
                        {w.pressure_psi > 0 ? `${w.pressure_psi.toFixed(1)} PSI` : '—'}
                      </span>
                    )}
                  </div>
                  {w.pressure_psi > 5 && (
                    <div
                      className={`text-[10px] mt-0.5 ${
                        Math.abs(w.pressure_delta_psi) >= 0.35 ? 'text-amber-300' : 'text-emerald-400'
                      }`}
                    >
                      Δ {w.pressure_delta_psi > 0 ? '+' : ''}
                      {w.pressure_delta_psi.toFixed(2)} PSI
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {state.pressure_adjustments.length > 0 && (
            <div className="text-[11px] text-amber-200 bg-carbon-950 border border-carbon-800 rounded px-2.5 py-1.5 font-mono">
              {tr('Stopp-Druckkorrektur', 'Pit pressure adjustment')}: {state.pressure_adjustments.join(' • ')}
            </div>
          )}

          {/* Weather, Grip & Tyre Crossover Status */}
          <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-1.5 text-[11px]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-slate-300 font-semibold">
                {state.weather_condition && state.weather_condition !== 'dry' ? (
                  <CloudRain className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                ) : (
                  <Droplets className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                )}
                <span>
                  {state.weather_condition === 'heavy_rain'
                    ? tr('Starkregen', 'Heavy Rain')
                    : state.weather_condition === 'wet'
                      ? tr('Nass / Regen', 'Wet / Rain')
                      : state.weather_condition === 'damp'
                        ? tr('Feuchte Strecke', 'Damp Track')
                        : tr('Trocken', 'Dry Track')}
                </span>
                {state.track_wetness_pct != null && state.track_wetness_pct > 0 && (
                  <span className="font-mono text-cyan-300">{state.track_wetness_pct.toFixed(0)}%</span>
                )}
              </div>
              <div className="flex items-center gap-1.5 font-mono text-[10px] text-slate-400">
                {(state.accel_slip_avg_pct ?? 0) >= 2.0 && (
                  <span
                    className={
                      (state.accel_slip_avg_pct ?? 0) >= 8.0 ? 'text-amber-300 font-semibold' : 'text-slate-400'
                    }
                  >
                    {tr('Schlupf', 'Slip')} {(state.accel_slip_avg_pct ?? 0).toFixed(1)}%
                  </span>
                )}
                {state.wetness_source && state.wetness_source !== 'none' && (
                  <span className="text-slate-500">
                    {state.wetness_source === 'manual'
                      ? tr('Manuell', 'Manual')
                      : state.wetness_source === 'physics'
                        ? tr('Geschätzt', 'Estimated')
                        : tr('Sim-Sensor', 'Sim Sensor')}
                  </span>
                )}
              </div>
            </div>

            {/* 2x3 Big Motorsport Touch Tyre Selector directly on Tyre Card (glove/tablet-friendly!) */}
            {canEdit && (
              <div className="space-y-1.5 pt-1">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-semibold">
                    {tr('Aktueller Reifen (1-Klick):', 'Mounted tyre (1-tap):')}
                  </span>
                  <span className="font-mono font-bold text-slate-200">
                    {state.tyre_compound || tr('Auto', 'Auto')}
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {(
                    [
                      {
                        id: 'hard',
                        code: 'RH',
                        label: tr('Hart', 'Hard'),
                        ring: '#ffffff',
                        ringOutline: '#64748b',
                        activeCls:
                          'tyre-btn-hard-active bg-slate-100/15 border-slate-200 text-slate-100 shadow-[0_0_12px_rgba(248,250,252,0.18)]',
                      },
                      {
                        id: 'medium',
                        code: 'RM',
                        label: tr('Mittel', 'Med'),
                        ring: '#facc15',
                        ringOutline: '#a16207',
                        activeCls:
                          'bg-amber-400/20 border-amber-400 text-amber-200 shadow-[0_0_12px_rgba(250,204,21,0.22)]',
                      },
                      {
                        id: 'soft',
                        code: 'RS',
                        label: tr('Weich', 'Soft'),
                        ring: '#f43f5e',
                        ringOutline: '#be123c',
                        activeCls:
                          'bg-rose-500/20 border-rose-500 text-rose-200 shadow-[0_0_12px_rgba(244,63,94,0.24)]',
                      },
                      {
                        id: 'inter',
                        code: 'IM',
                        label: 'Inter',
                        ring: '#10b981',
                        ringOutline: '#047857',
                        activeCls:
                          'bg-emerald-500/20 border-emerald-400 text-emerald-200 shadow-[0_0_12px_rgba(16,185,129,0.24)]',
                      },
                      {
                        id: 'wet',
                        code: 'W',
                        label: 'Wet',
                        ring: '#38bdf8',
                        ringOutline: '#0369a1',
                        activeCls:
                          'bg-sky-500/20 border-sky-400 text-sky-200 shadow-[0_0_12px_rgba(56,189,248,0.24)]',
                      },
                      {
                        id: 'auto',
                        code: 'AUTO',
                        label: tr('Sim / Auto', 'Sim / Auto'),
                        ring: '#22d3ee',
                        ringOutline: '#0e7490',
                        activeCls:
                          'bg-cyan-500/15 border-cyan-400 text-cyan-200 shadow-[0_0_12px_rgba(34,211,238,0.2)]',
                      },
                    ] as const
                  ).map((opt) => {
                    const activeKey = state.effective_tyre_compound ?? state.config.tyre_compound_override ?? 'auto'
                    const isActive = activeKey === opt.id || (activeKey === 'slick' && opt.id === 'medium')
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => updateCfg({ tyre_compound_override: opt.id })}
                        className={`flex items-center gap-2 px-2.5 py-2 min-h-[52px] rounded-lg border-2 text-left transition active:scale-[0.98] ${
                          isActive
                            ? opt.activeCls
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        }`}
                      >
                        {opt.id === 'auto' ? (
                          <span
                            className="w-7 h-7 rounded-full border-2 border-dashed border-cyan-400 text-cyan-300 flex items-center justify-center text-xs font-extrabold shrink-0"
                            aria-hidden="true"
                          >
                            A
                          </span>
                        ) : (
                          <span
                            className="w-7 h-7 rounded-full flex items-center justify-center shrink-0"
                            style={{
                              backgroundColor: '#111827',
                              border: `3.5px solid ${opt.ring}`,
                              boxShadow: `0 0 0 1px ${opt.ringOutline}`,
                            }}
                            aria-hidden="true"
                          >
                            <span className="w-2 h-2 rounded-full bg-slate-500" />
                          </span>
                        )}
                        <span className="min-w-0 leading-tight">
                          <span className="block text-sm font-extrabold font-mono tracking-tight">
                            {opt.code}
                          </span>
                          <span className="block text-[11px] opacity-85 truncate">{opt.label}</span>
                        </span>
                        {isActive && (
                          <span className="ml-auto text-xs font-extrabold shrink-0" aria-hidden="true">
                            ✓
                          </span>
                        )}
                      </button>
                    )
                  })}
                </div>
                {state.tyre_compound_assumed_on_pit && (
                  <div className="text-[11px] font-medium px-2.5 py-1.5 rounded-md bg-amber-500/15 border border-amber-400/45 text-amber-200">
                    {tr(
                      'Nach Boxenstopp vorausgewählt — bei Abweichung kurz den gewählten Reifen antippen.',
                      'Auto-selected after pit stop — tap the mounted tyre above if you chose a different set.'
                    )}
                  </div>
                )}
              </div>
            )}
            {state.crossover_status &&
              state.crossover_status !== 'optimal' &&
              state.crossover_status !== 'stay_slicks' &&
              state.crossover_recommendation && (
                <div
                  className={`p-2 rounded border font-semibold ${
                    state.active_tyre_category === 'unknown'
                      ? 'bg-cyan-500/15 border-cyan-400/50 text-cyan-200'
                      : state.crossover_status === 'switch_to_wets'
                        ? 'bg-rose-500/15 border-rose-500/50 text-rose-200'
                        : state.crossover_status === 'switch_to_inters'
                          ? 'bg-amber-500/15 border-amber-400/50 text-amber-200'
                          : 'bg-cyan-500/15 border-cyan-400/50 text-cyan-200'
                  }`}
                >
                  {state.crossover_recommendation}
                </div>
              )}
          </div>

          {/* Pace-Based Tyre Degradation Meter (crucial for GT7 & endurance stints) */}
          <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div>
              <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                {tr(`Pace-Verschleiß (Stint-Runde ${state.stint_laps ?? 0})`, `Pace Degradation (Stint Lap ${state.stint_laps ?? 0})`)}
              </span>
              <span className="font-mono text-slate-200">
                {(state.stint_laps ?? 0) >= 3
                  ? state.tyre_deg_status === 'improving'
                    ? state.weather_condition && state.weather_condition !== 'dry'
                      ? tr(
                          `Strecke trocknet ab (${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/R schneller) — Verschleißmessung pausiert`,
                          `Track drying (${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/lap quicker) — wear estimate paused`
                        )
                      : tr(
                          `Pace steigt (${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/R schneller vs Start)`,
                          `Pace improving (${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/lap quicker vs start)`
                        )
                    : tr(
                        `+${(state.tyre_deg_delta_s ?? 0).toFixed(2)}s/R vs Basis (~+${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/R Abbau)`,
                        `+${(state.tyre_deg_delta_s ?? 0).toFixed(2)}s/lap vs base (~+${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/lap drop)`
                      )
                  : tr('Sammelt Stint-Basispace (ab Runde 3)', 'Collecting stint baseline (from lap 3)')}
              </span>
              {(state.filtered_outliers_count ?? 0) > 0 && (
                <span className="block text-[10px] text-amber-300/90 mt-0.5">
                  {tr(
                    `${state.filtered_outliers_count} Ausreißer / Dreher / Boxenrunde(n) sauber herausgefiltert`,
                    `${state.filtered_outliers_count} outlier / spin / pit lap(s) filtered out`
                  )}
                </span>
              )}
            </div>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                state.tyre_deg_status === 'cliff'
                  ? 'bg-rose-500/20 text-rose-300 border border-rose-500/50'
                  : state.tyre_deg_status === 'gradual'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                    : state.tyre_deg_status === 'improving'
                      ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-400/50'
                      : state.tyre_deg_status === 'fresh'
                        ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/40'
                        : 'bg-carbon-800 text-slate-400 border border-carbon-700'
              }`}
            >
              {state.tyre_deg_status === 'cliff'
                ? tr('REIFEN-CLIFF!', 'TYRE CLIFF!')
                : state.tyre_deg_status === 'gradual'
                  ? tr('BAUT AB', 'DEGRADING')
                  : state.tyre_deg_status === 'improving'
                    ? state.weather_condition && state.weather_condition !== 'dry'
                      ? tr('TROCKNET AB', 'TRACK DRYING')
                      : tr('PACE STEIGT', 'IMPROVING')
                    : state.tyre_deg_status === 'fresh'
                      ? tr('FRISCH / STABIL', 'FRESH / STABLE')
                      : tr('ERMITTLE', 'MEASURING')}
            </span>
          </div>
        </div>
      </div>

      {/* AI Chief Strategist Panel: Hands-Free Auto Plan A / B / C */}
      <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
              <Bot className="w-4 h-4 text-cyan-300" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">
                  {tr('KI-Taktikberater — Plan A / B / C', 'AI Tactical Strategist — Plan A / B / C')}
                </h2>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    state.config.auto_tactics_enabled
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : 'bg-carbon-800 text-slate-400 border-carbon-700'
                  }`}
                >
                  {state.config.auto_tactics_enabled
                    ? tr('AUTO-BETRIEB AKTIV (HANDS-FREE)', 'AUTO MODE ACTIVE (HANDS-FREE)')
                    : tr('AUTO AUS', 'AUTO OFF')}
                </span>
                {(loadingTactics || recomputingTactics) && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-400/40">
                    <Loader2 className="w-3 h-3 animate-spin" />
                    {tr('Aktualisiere Plan...', 'Recalculating...')}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                {state.last_tactical_trigger
                  ? `${tr('Letztes Update', 'Last update')} (${state.last_tactical_updated_at}): ${state.last_tactical_trigger}`
                  : tr(
                      'Aktualisiert im Rennen vollautomatisch: Runde 2, Boxenfenster (≤4 R), FCY, alle 5 Runden oder per Lenkrad-Taste „RequestStrategyUpdate“.',
                      'Updates automatically during the race: Lap 2, pit window (≤4 laps), FCY, every 5 laps, or via wheel button "RequestStrategyUpdate".'
                    )}
                {activeTacticalPlan ? ` • ${activeTacticalPlan.model_used}` : ''}
              </p>
            </div>
          </div>

          {canEdit && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowManualTactics((v) => !v)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 transition"
              >
                {showManualTactics ? tr('Co-Pilot ausblenden', 'Hide Co-Pilot') : tr('Co-Pilot / Manuell', 'Co-Pilot / Manual')}
              </button>
              <button
                type="button"
                disabled={loadingTactics}
                onClick={() => runTacticalAdvisor(tacticNote, false)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 disabled:opacity-40 transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {loadingTactics ? tr('Berechne...', 'Calculating...') : tr('Jetzt aktualisieren', 'Refresh Now')}
              </button>
            </div>
          )}
        </div>

        {/* Optional Co-Pilot / Manual Override Controls (hidden by default for clean hands-free Pitwall) */}
        {showManualTactics && (
          <div className="p-3 rounded-lg bg-carbon-950/70 border border-carbon-800 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] text-slate-400">
                {tr(
                  'Optional für Co-Pilot am Tablet oder Trocken-Test (im Rennen nicht nötig):',
                  'Optional for a co-pilot on a tablet or offline test (not needed while driving):'
                )}
              </span>
              <button
                type="button"
                disabled={loadingTactics || !geminiConfigured}
                onClick={() => runTacticalAdvisor(tacticNote, true)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[11px] font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 disabled:opacity-40 transition"
              >
                <Volume2 className="w-3 h-3 text-cyan-400" />
                {tr('Empfehlung vorlesen', 'Speak Recommendation')}
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {tacticalPresets.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  disabled={loadingTactics}
                  onClick={() => {
                    setTacticNote(p.note)
                    runTacticalAdvisor(p.note, false)
                  }}
                  className="px-2.5 py-1 rounded-md text-[11px] bg-carbon-800 border border-carbon-700 text-slate-300 hover:border-cyan-400 hover:text-cyan-200 disabled:opacity-40 transition"
                >
                  {p.label}
                </button>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                runTacticalAdvisor(tacticNote, false)
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={tacticNote}
                onChange={(e) => setTacticNote(e.target.value)}
                placeholder={tr(
                  "Was-wäre-wenn Frage (z. B. 'P4 war an der Box', 'Wetter wird feucht')...",
                  "What-if question (e.g. 'P4 just pitted', 'Track getting damp')..."
                )}
                className="flex-1 bg-carbon-900 border border-carbon-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
              />
              <button
                type="submit"
                disabled={loadingTactics}
                className="px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400 disabled:opacity-40 transition"
              >
                <Send className="w-3.5 h-3.5" />
              </button>
            </form>
          </div>
        )}

        {/* Live Plan A / B / C Cards (auto-pushed via WebSocket!) */}
        {activeTacticalPlan ? (
          <div className="space-y-3 pt-1">
            {activeTacticalPlan.radio_summary && (
              <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-200">
                <span className="flex items-center gap-2">
                  <Radio className="w-4 h-4 text-amber-400 shrink-0" />
                  <span>
                    <strong>
                      {tr('Chefstratege', 'Chief Strategist')} ({activeTacticalPlan.recommended_plan}):
                    </strong>{' '}
                    {isDe ? `„${activeTacticalPlan.radio_summary}“` : `"${activeTacticalPlan.radio_summary}"`}
                  </span>
                </span>
                {activeTacticalPlan.audio_url && (
                  <audio ref={tacticAudioRef} controls src={activeTacticalPlan.audio_url} className="h-7 w-full sm:w-64" />
                )}
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
              {activeTacticalPlan.variants.map((v) => {
                const isLow = v.risk_level === 'Niedrig' || v.risk_level === 'Low'
                const isHigh = v.risk_level === 'Hoch' || v.risk_level === 'High'
                const riskCls = isLow
                  ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                  : isHigh
                    ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                    : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                const riskLabel = isLow
                  ? tr('Niedrig', 'Low')
                  : isHigh
                    ? tr('Hoch', 'High')
                    : tr('Mittel', 'Medium')

                return (
                  <div
                    key={v.plan_code}
                    className={`rounded-xl p-3.5 border flex flex-col justify-between space-y-2.5 ${
                      v.recommended
                        ? 'bg-emerald-500/5 border-emerald-400/60 shadow-[0_0_20px_rgba(16,185,129,0.08)]'
                        : 'bg-carbon-950 border-carbon-800'
                    }`}
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs font-extrabold uppercase tracking-wider text-cyan-300">
                            {v.plan_code}
                          </span>
                          {v.recommended && (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-400/50">
                              <CheckCircle2 className="w-3 h-3" /> {tr('EMPFOHLEN', 'RECOMMENDED')}
                            </span>
                          )}
                        </div>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border ${riskCls}`}>
                          {tr('Risiko', 'Risk')}: {riskLabel}
                        </span>
                      </div>

                      <div className="text-sm font-bold text-slate-100">{v.title}</div>

                      <div className="grid grid-cols-2 gap-1.5 text-[11px] font-mono tabular-nums">
                        <div className="p-1.5 rounded bg-carbon-900 border border-carbon-800">
                          <span className="text-[9px] text-slate-500 block">{tr('BOXENFENSTER', 'PIT WINDOW')}</span>
                          <span className="text-slate-100 font-semibold">{v.pit_window}</span>
                        </div>
                        <div className="p-1.5 rounded bg-carbon-900 border border-carbon-800">
                          <span className="text-[9px] text-slate-500 block">{tr('NACHTANKEN', 'REFUEL')}</span>
                          <span className="text-amber-300 font-semibold">
                            {v.refuel_l > 0 ? `+${v.refuel_l.toFixed(1)} L` : '0 L'}
                          </span>
                        </div>
                      </div>

                      <div className="text-[11px] text-cyan-200 bg-carbon-900 border border-carbon-800 rounded px-2 py-1">
                        <strong>{tr('Reifen', 'Tyres')}:</strong> {v.tyre_action}
                      </div>

                      <p className="text-xs text-slate-300 leading-relaxed">{v.rationale}</p>
                    </div>

                    <div className="pt-2 border-t border-carbon-800 text-[11px] text-slate-400">
                      <strong className="text-slate-300">{tr('Wann wählen', 'Trigger')}:</strong> {v.trigger_condition}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-500 bg-carbon-950/60 border border-carbon-800 rounded-lg p-3">
            {tr(
              'Sobald du im Rennen Runde 2 abschließt (oder unten ein Test-Szenario startest und auf „Jetzt aktualisieren“ klickst), erscheinen hier automatisch deine 3 Strategie-Varianten.',
              'As soon as you finish Lap 2 in a race (or trigger a demo scenario below and click "Refresh Now"), your 3 strategy variants will appear here automatically.'
            )}
          </div>
        )}
      </div>

      {/* Bottom Row: Optional Race Settings (Driver only) + Live Radio Log */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Optional Strategy Settings */}
        {canEdit && (
        <div className="xl:col-span-5 bg-carbon-900 border border-carbon-700 rounded-xl p-4 space-y-3 text-xs">
          <div className="font-bold text-slate-100">
            {tr('Strategie-Optionen (Renndistanz kommt automatisch aus SimHub)', 'Strategy Options (Race distance auto-detected from simulator)')}
          </div>

          <div>
            <div className="text-[11px] text-slate-400 mb-1.5">
              {tr(
                'Renndistanz-Quelle (Override nur nötig, falls z. B. GT7 keine Restzeit sendet):',
                'Race distance source (manual override only needed if e.g. GT7 omits time left):'
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button
                onClick={() => updateCfg({ distance_override_mode: 'auto' })}
                className={`px-2.5 py-1 rounded border text-[11px] font-medium transition ${
                  state.config.distance_override_mode === 'auto'
                    ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400'
                    : 'bg-carbon-800 text-slate-300 border-carbon-700'
                }`}
              >
                Auto (SimHub)
              </button>
              {[20, 30, 45, 60].map((m) => (
                <button
                  key={m}
                  onClick={() => updateCfg({ distance_override_mode: 'time_min', distance_override_value: m })}
                  className={`px-2 py-1 rounded border text-[11px] transition ${
                    state.config.distance_override_mode === 'time_min' &&
                    state.config.distance_override_value === m
                      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400'
                      : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                  }`}
                >
                  {m} {tr('Min', 'min')}
                </button>
              ))}
              {[10, 20, 30].map((laps) => (
                <button
                  key={laps}
                  onClick={() => updateCfg({ distance_override_mode: 'laps', distance_override_value: laps })}
                  className={`px-2 py-1 rounded border text-[11px] transition ${
                    state.config.distance_override_mode === 'laps' &&
                    state.config.distance_override_value === laps
                      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400'
                      : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                  }`}
                >
                  {laps} {tr('Runden', 'Laps')}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                {tr('Pflicht-Boxenstopps (z. B. GT7 Daily C)', 'Mandatory Pit Stops (e.g. GT7 Daily C)')}
              </label>
              <div className="flex items-center gap-1">
                {[0, 1, 2].map((cnt) => (
                  <button
                    key={cnt}
                    onClick={() => updateCfg({ mandatory_pit_stops: cnt })}
                    className={`flex-1 py-1 rounded border text-[11px] font-mono ${
                      (state.config.mandatory_pit_stops ?? 0) === cnt
                        ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400'
                        : 'bg-carbon-800 text-slate-400 border-carbon-700'
                    }`}
                  >
                    {cnt === 0 ? tr('Keine', 'None') : `${cnt}×`}
                  </button>
                ))}
              </div>
              {(state.config.mandatory_pit_stops ?? 0) > 0 && (
                <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                  <span>
                    {tr('Absolviert', 'Completed')}:{' '}
                    <strong className="text-cyan-300">{state.pit_stops_completed ?? 0}</strong> /{' '}
                    {state.config.mandatory_pit_stops}
                  </span>
                  {(state.pit_stops_completed ?? 0) > 0 && (
                    <button
                      type="button"
                      onClick={() => updateCfg({ pit_stops_completed: 0 })}
                      className="text-amber-300 hover:underline"
                    >
                      Reset
                    </button>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-col justify-between">
              <label className="block text-[11px] text-slate-400 mb-1">
                {tr('Boxenstopp-Zeitverlust (s)', 'Pit Stop Time Loss (s)')}
              </label>
              <div className="flex items-center gap-1">
                {[20, 25, 30, 35].map((sec) => (
                  <button
                    key={sec}
                    onClick={() => updateCfg({ pit_stop_loss_s: sec })}
                    className={`flex-1 py-1 rounded border text-[11px] font-mono ${
                      Math.round(state.config.pit_stop_loss_s ?? 25) === sec
                        ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400'
                        : 'bg-carbon-800 text-slate-400 border-carbon-700'
                    }`}
                  >
                    {sec}s
                  </button>
                ))}
              </div>
              <label className="flex items-center gap-2 cursor-pointer text-slate-300 pt-1.5">
                <input
                  type="checkbox"
                  checked={Boolean(state.config.mandatory_tyre_change)}
                  onChange={(e) => updateCfg({ mandatory_tyre_change: e.target.checked })}
                  className="rounded border-carbon-600 bg-carbon-950 text-cyan-400"
                />
                {tr('Pflicht-Reifenwechsel', 'Mandatory tyre change')}
              </label>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                {tr('Sprit-Reserve (Runden)', 'Fuel Safety Margin (Laps)')}
              </label>
              <div className="flex gap-1">
                {[0.5, 1.0, 1.5].map((r) => (
                  <button
                    key={r}
                    onClick={() => updateCfg({ safety_margin_laps: r })}
                    className={`flex-1 py-1 rounded border text-[11px] font-mono ${
                      state.config.safety_margin_laps === r
                        ? 'bg-amber-500/20 text-amber-300 border-amber-400'
                        : 'bg-carbon-800 text-slate-400 border-carbon-700'
                    }`}
                  >
                    +{r.toFixed(1)}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                {tr('Ziel-Reifendruck (PSI)', 'Target Tyre Pressure (PSI)')}
              </label>
              <input
                type="number"
                step="0.1"
                min="18"
                max="40"
                value={state.config.target_tyre_psi}
                onChange={(e) => {
                  const v = parseFloat(e.target.value)
                  if (Number.isFinite(v) && v >= 18 && v <= 40) {
                    updateCfg({ target_tyre_psi: v })
                  }
                }}
                className="w-full bg-carbon-950 border border-carbon-700 rounded px-2.5 py-1 font-mono text-slate-100"
              />
            </div>
          </div>

          <div className="pt-1">
            <label className="block text-[11px] text-slate-400 mb-1">
              {tr('Wetter-Status (Pitwall-Override für GT7)', 'Weather Condition (Pitwall Override for GT7)')}
            </label>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { id: 'auto', label: 'Auto' },
                  { id: 'dry', label: tr('Trocken', 'Dry') },
                  { id: 'damp', label: tr('Feucht', 'Damp') },
                  { id: 'wet', label: tr('Nass', 'Wet') },
                  { id: 'heavy_rain', label: tr('Starkregen', 'Heavy Rain') },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => updateCfg({ weather_override: opt.id })}
                  className={`px-2.5 py-1 rounded border text-[11px] transition ${
                    (state.config.weather_override ?? 'auto') === opt.id
                      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400 font-semibold'
                      : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5 pt-1">
            <label className="flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={state.config.urgent_flag_radio_enabled}
                onChange={(e) => updateCfg({ urgent_flag_radio_enabled: e.target.checked })}
                className="rounded border-carbon-600 bg-carbon-950 text-cyan-400"
              />
              {tr(
                'Akute Warnungen (Gelbe/Blaue Flagge, FCY) sofort per Boxenfunk ansagen',
                'Announce urgent alerts (Yellow/Blue flags, FCY) immediately over pit radio'
              )}
            </label>
            <label className="flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={state.config.auto_tactics_enabled}
                onChange={(e) => updateCfg({ auto_tactics_enabled: e.target.checked })}
                className="rounded border-carbon-600 bg-carbon-950 text-cyan-400"
              />
              {tr(
                'KI-Taktikberater (Plan A/B/C) vollautomatisch im Rennen auslösen',
                'Trigger AI Tactical Strategist (Plan A/B/C) automatically during races'
              )}
            </label>
          </div>
        </div>
        )}

        {/* Race Radio Log + Offline Demo Tester */}
        <div className={`${canEdit ? 'xl:col-span-7' : 'xl:col-span-12'} bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-bold text-slate-100 flex items-center gap-1.5">
              <Radio className="w-4 h-4 text-amber-400" />
              {tr('Rennfunk-Protokoll', 'Race Radio Log')} {canEdit ? tr('& Szenario-Test', '& Scenario Test') : '(Live)'}
            </div>
            {canEdit && (
            <div className="flex flex-wrap gap-1.5">
              {[
                { id: 'pit_window', label: tr('Boxenfenster', 'Pit Window') },
                { id: 'box_now', label: 'BOX NOW' },
                { id: 'fuel_save', label: 'Fuel Save' },
                { id: 'yellow_flag', label: tr('Gelbe Flagge', 'Yellow Flag') },
                { id: 'blue_flag', label: tr('Blaue Flagge', 'Blue Flag') },
                { id: 'rain_crossover', label: tr('Regen-Crossover', 'Rain Crossover') },
              ].map((s) => (
                <button
                  key={s.id}
                  disabled={simulating !== null}
                  onClick={() => runSimulation(s.id, true)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] bg-carbon-800 border border-carbon-700 text-slate-200 hover:border-amber-400 hover:text-amber-300 disabled:opacity-40 transition"
                  title={tr('Simuliert dieses Rennszenario inkl. Boxenfunk', 'Simulates this race scenario including pit radio')}
                >
                  {geminiConfigured ? <Volume2 className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                  {simulating === s.id ? '...' : s.label}
                </button>
              ))}
            </div>
            )}
          </div>

          {demoAudioUrl && (
            <audio ref={audioRef} controls src={demoAudioUrl} className="w-full h-8" />
          )}

          <div className="space-y-1.5 max-h-40 overflow-y-auto">
            {state.recent_alerts.length === 0 ? (
              <div className="text-xs text-slate-500 py-4 text-center">
                {tr(
                  'Noch keine Rennfunk-Meldungen. Klicke oben auf ein Test-Szenario oder starte ein Rennen in SimHub.',
                  'No race radio alerts yet. Click a test scenario above or start a race in your simulator.'
                )}
              </div>
            ) : (
              state.recent_alerts.map((a, idx) => (
                <div
                  key={`${a.timestamp}-${idx}`}
                  className={`p-2 rounded-lg border text-xs flex items-start justify-between gap-3 ${
                    a.severity === 'critical'
                      ? 'bg-rose-500/15 border-rose-500/40 text-rose-100'
                      : a.severity === 'warning'
                        ? 'bg-amber-500/15 border-amber-500/40 text-amber-100'
                        : 'bg-carbon-950 border-carbon-800 text-slate-200'
                  }`}
                >
                  <div>
                    <div className="font-bold text-[11px]">
                      {a.title}{' '}
                      {a.urgent && (
                        <span className="text-[9px] px-1 rounded bg-white/10 ml-1">
                          {tr('SOFORT', 'URGENT')}
                        </span>
                      )}
                    </div>
                    <div className="italic opacity-90 mt-0.5">
                      {isDe ? `„${a.radio_script}“` : `"${a.radio_script}"`}
                    </div>
                  </div>
                  <span className="font-mono text-[10px] text-slate-400 shrink-0">{a.timestamp}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
