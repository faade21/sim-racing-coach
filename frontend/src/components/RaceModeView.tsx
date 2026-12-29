import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bot,
  CheckCircle2,
  Flag,
  Fuel,
  Gauge,
  Play,
  Radio,
  Send,
  ShieldAlert,
  Sparkles,
  Timer,
  Volume2,
  Wrench,
} from 'lucide-react'
import { api, getAuthToken } from '../api'
import type { RaceConfig, RaceStrategyState, TacticalPlanResponse } from '../types'

interface Props {
  geminiConfigured: boolean
  canEdit: boolean
  activeRigDriver: string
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

const FLAG_STYLES: Record<string, { label: string; cls: string }> = {
  FCY: { label: 'FULL COURSE YELLOW', cls: 'bg-amber-500 text-black animate-pulse' },
  YELLOW: { label: 'GELBE FLAGGE', cls: 'bg-yellow-400 text-black animate-pulse' },
  BLUE: { label: 'BLAUE FLAGGE — SCHNELLERES AUTO', cls: 'bg-blue-500 text-white animate-pulse' },
  WHITE: { label: 'WEISSE FLAGGE (LETZTE RUNDE)', cls: 'bg-slate-100 text-black' },
  BLACK: { label: 'SCHWARZE FLAGGE / STRAFE', cls: 'bg-rose-600 text-white animate-pulse' },
  CHECKERED: { label: 'ZIELFLAGGE', cls: 'bg-emerald-500 text-black' },
  GREEN: { label: 'GRÜN — FREIE FAHRT', cls: 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40' },
}

const TACTICAL_PRESETS = [
  { label: 'Optimale Strategie (Plan A/B/C)', note: '' },
  { label: 'Undercut gegen Vordermann?', note: 'Lohnt sich ein Undercut gegen den Vordermann oder eher Overcut?' },
  { label: 'Safety Car / FCY jetzt!', note: 'Gerade wurde Full Course Yellow / Safety Car ausgelöst — sofort rein oder draußen bleiben?' },
  { label: 'Regen droht in ~5 Runden', note: 'In ca. 5 Runden könnte Regen einsetzen — wie passe ich Stopp & Reifen an?' },
  { label: 'Fuel-Save ohne Stopp?', note: 'Kann ich mit Lift & Coast einen Boxenstopp sparen und lohnt sich das zeitlich?' },
]

export const RaceModeView: React.FC<Props> = ({
  geminiConfigured,
  canEdit,
  activeRigDriver,
  onOpenDriverSwitcher,
}) => {
  const [state, setState] = useState<RaceStrategyState | null>(null)
  const [simulating, setSimulating] = useState<string | null>(null)
  const [togglingPitConfirm, setTogglingPitConfirm] = useState(false)
  const [demoAudioUrl, setDemoAudioUrl] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement>(null)

  const [tacticalPlan, setTacticalPlan] = useState<TacticalPlanResponse | null>(null)
  const [loadingTactics, setLoadingTactics] = useState(false)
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
      const qs = token ? `?token=${encodeURIComponent(token)}` : ''
      ws = new WebSocket(`${proto}//${window.location.host}/api/ws/race${qs}`)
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
  }, [])

  // Ensure backend is switched to 'race' whenever a Driver opens RaceModeView
  useEffect(() => {
    if (canEdit && state && state.active_mode !== 'race') {
      api.updateRaceConfig({ mode: 'race' }).then(setState).catch(() => {})
    }
  }, [canEdit, state?.active_mode])

  const updateCfg = async (patch: Partial<RaceConfig> & { pit_stops_completed?: number }) => {
    const next = await api.updateRaceConfig(patch)
    setState(next)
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
        Lade Rennmodus &amp; Pitwall-Strategie...
      </div>
    )
  }

  const primaryFlag = state.active_flags[0] || 'GREEN'
  const flagInfo = FLAG_STYLES[primaryFlag] || FLAG_STYLES.GREEN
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
      {/* Loud Guardrail Banner if Backend is still in Practice/Coaching Mode (zero silent surprises!) */}
      {state.active_mode !== 'race' && (
        <div className="bg-rose-500/20 border-2 border-rose-500 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <ShieldAlert className="w-6 h-6 text-rose-300 shrink-0" />
            <div>
              <div className="text-xs font-extrabold uppercase tracking-wider text-rose-200">
                ACHTUNG: Backend läuft noch im Trainings-/Coach-Modus!
              </div>
              <div className="text-xs text-rose-100 mt-0.5">
                {canEdit
                  ? 'Aktuell laufen Fahrtechnik-Tipps statt Sprit- & Boxenstrategie-Funk.'
                  : 'Du bist als Beobachter (nicht angemeldet) aktiv — bitte oben rechts als Fahrer anmelden, damit der Rennmodus-Funk aktiviert wird.'}
              </div>
            </div>
          </div>
          {canEdit && (
            <button
              type="button"
              onClick={() => updateCfg({ mode: 'race' })}
              className="px-3 py-1.5 rounded-lg text-xs font-extrabold bg-rose-500 text-white hover:bg-rose-400 transition shrink-0"
            >
              Rennmodus jetzt aktivieren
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

          <span
            className={`px-2 py-1 rounded text-[10px] font-extrabold uppercase tracking-wider border ${
              state.active_mode === 'race'
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                : 'bg-rose-500/20 text-rose-300 border-rose-500/50'
            }`}
          >
            {state.active_mode === 'race' ? 'RENN-FUNK AKTIV' : 'TRAININGS-MODUS'}
          </span>

          <div className="text-xs min-w-0">
            <div className="font-bold text-slate-100 truncate">
              {state.track_name || 'Rennmodus Standby'} {state.car_model ? `• ${state.car_model}` : ''}
            </div>
            <div className="text-[11px] text-slate-400">
              {state.is_simulated_demo
                ? 'Simuliertes Demo-Rennen (zum Testen)'
                : state.simhub_connected
                  ? `${state.game} • ${state.session_type || 'Live'}`
                  : state.track_name
                    ? `${state.game} • Pausiert (letzter Live-Stand eingefroren)`
                    : 'Wartet auf SimHub Live-Daten (oder unten Demo-Szenario testen)'}
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2 sm:gap-2.5 font-mono tabular-nums">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 flex-1 sm:flex-initial">
            <button
              type="button"
              disabled={!canEdit || !onOpenDriverSwitcher}
              onClick={() => onOpenDriverSwitcher?.()}
              title={canEdit ? 'Tippen für schnellen Fahrerwechsel' : 'Aktueller Stint-Fahrer'}
              className={`px-2.5 py-1.5 rounded-lg bg-carbon-950 border text-center transition ${
                canEdit && onOpenDriverSwitcher
                  ? 'border-cyan-500/40 hover:border-cyan-400 hover:bg-cyan-500/10 cursor-pointer'
                  : 'border-carbon-700 cursor-default'
              }`}
            >
              <div className="text-[9px] uppercase text-slate-400">Stint-Fahrer {canEdit ? '▾' : ''}</div>
              <div
                className={`text-sm font-bold font-sans truncate ${
                  activeRigDriver ? 'text-cyan-300' : 'text-amber-300'
                }`}
              >
                {activeRigDriver || 'Keiner'}
              </div>
            </button>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-700 text-center">
              <div className="text-[9px] uppercase text-slate-500">Position</div>
              <div className="text-sm font-bold text-cyan-300">
                {state.position > 0 ? `P${state.position}` : '—'}
                {state.opponents_count > 0 && <span className="text-slate-500 text-xs">/{state.opponents_count}</span>}
              </div>
            </div>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-700 text-center">
              <div className="text-[9px] uppercase text-slate-500 flex items-center gap-1 justify-center">
                <Timer className="w-3 h-3" /> Rest
              </div>
              <div className="text-sm font-bold text-slate-100">
                {state.session_time_left_s > 0 ? formatClock(state.session_time_left_s) : '—'}
                {state.laps_remaining_in_race !== null && (
                  <span className="text-amber-300 ml-1 text-xs">~{Math.round(state.laps_remaining_in_race)}R</span>
                )}
              </div>
            </div>

            <div className="px-2.5 py-1.5 rounded-lg bg-carbon-950 border border-carbon-700 text-center">
              <div className="text-[9px] uppercase text-slate-500">Pit-Limit</div>
              <div className="text-sm font-bold text-amber-300">
                {state.pit_speed_limit_kmh ? `${state.pit_speed_limit_kmh.toFixed(0)} km/h` : '60 / 80'}
              </div>
            </div>
          </div>

          {canEdit && (
            <button
              type="button"
              disabled={togglingPitConfirm}
              onClick={handleTogglePitConfirm}
              title="Boxenstopp für diese Runde bestätigen (oder per Lenkrad-Action CoachBridgePlugin.ConfirmPitStop)"
              className={`w-full sm:w-auto px-4 py-3 sm:py-2.5 rounded-xl sm:rounded-lg text-sm sm:text-xs font-extrabold tracking-wide border transition flex items-center justify-center gap-2 disabled:opacity-50 ${
                state.pit_confirmed
                  ? 'bg-emerald-500 text-black border-emerald-400 hover:bg-emerald-400 shadow-lg shadow-emerald-500/20'
                  : 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-emerald-400 hover:text-emerald-300'
              }`}
            >
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              {state.pit_confirmed ? 'BOX BESTÄTIGT (Stay Out)' : 'Pit Confirm'}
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
                BOX BESTÄTIGT — CREW BEREIT (Auto-Reset bei Boxenausfahrt)
              </div>
              <div className="text-sm font-semibold text-slate-100 mt-0.5">
                {state.pit_confirm_checklist || 'Boxenstopp für diese Runde bestätigt.'}
              </div>
            </div>
          </div>
          <span className="text-[11px] font-mono text-emerald-300/90">
            Weitere BOX-NOW-Meldungen pausiert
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
              Sprit &amp; Boxenstopp
            </h2>
            <span className="text-[10px] font-mono text-slate-400">
              Reserve: +{state.config.safety_margin_laps.toFixed(1)} R
            </span>
          </div>

          <div className={`p-3 rounded-lg border text-xs font-semibold ${fuelBannerStyle}`}>
            {state.pit_recommendation}
          </div>

          <div className="grid grid-cols-2 gap-2.5 font-mono tabular-nums">
            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">Aktuell im Tank</div>
              <div className="text-xl font-bold text-cyan-300">
                {state.fuel_l.toFixed(1)} <span className="text-xs font-normal text-slate-400">L</span>
              </div>
              <div className="mt-1.5 w-full h-1.5 bg-carbon-800 rounded overflow-hidden">
                <div className="h-full bg-cyan-400" style={{ width: `${fuelPct}%` }} />
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">Reichweite</div>
              <div className="text-xl font-bold text-slate-100">
                {state.fuel_per_lap_l > 0.05 ? state.fuel_laps_remaining.toFixed(1) : '—'}{' '}
                <span className="text-xs font-normal text-slate-400">Runden</span>
              </div>
              <div className="text-[10px] text-slate-400 mt-1">
                {state.fuel_per_lap_l > 0.05
                  ? `Ø ${state.fuel_per_lap_l.toFixed(2)} L / Runde${state.fuel_burn_source === 'live_est' ? ' (Live)' : ''}`
                  : 'Verbrauch wird ermittelt...'}
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">Nachtanken beim Stopp</div>
              <div className="text-xl font-bold text-amber-300">
                {state.refuel_required_l > 0 ? `+${state.refuel_required_l.toFixed(1)} L` : '0.0 L'}
              </div>
              <div className="text-[10px] text-slate-400 mt-0.5">
                Stopps offen: {state.pit_stops_remaining}
                {(state.config.mandatory_pit_stops ?? 0) > 0 && (
                  <span className="text-amber-300 ml-1">
                    (Pflicht: {state.pit_stops_completed ?? 0}/{state.config.mandatory_pit_stops})
                  </span>
                )}
              </div>
            </div>

            <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800">
              <div className="text-[10px] text-slate-500">Boxenfenster in</div>
              <div className="text-xl font-bold text-slate-100">
                {state.pit_window_laps_left !== null ? `${state.pit_window_laps_left.toFixed(1)} R` : '—'}
              </div>
              <div className="text-[10px] text-slate-400 mt-0.5">
                Quelle: {state.distance_source.replace('_', ' ')}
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
                      ? 'Spritsparen spart Extra-Stopp'
                      : `Früh sparen: ${state.fuel_save_target_stops} statt ${(state.fuel_save_target_stops ?? 0) + 1} Stopps`}
                    :
                  </strong>{' '}
                  Ziel{' '}
                  <strong className="font-mono text-cyan-300">
                    {(state.fuel_target_per_lap_l ?? 0).toFixed(1)} L/Runde
                  </strong>{' '}
                  (−{(state.fuel_save_per_lap_l ?? 0).toFixed(1)} L / −{(state.fuel_save_pct ?? 0).toFixed(0)}%) →{' '}
                  <strong className="text-emerald-300 font-mono">
                    +{(state.fuel_save_net_gain_s ?? 0).toFixed(0)}s netto
                  </strong>{' '}
                  gegenüber {(state.config.pit_stop_loss_s ?? 25).toFixed(0)}s Boxenstopp!
                </span>
              </div>
              <div className="pl-6 text-[10px] text-cyan-200/80 font-mono">
                Pace-Modell:{' '}
                {state.fuel_save_model_source === 'telemetry'
                  ? `Aus Telemetrie gelernt (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} saubere Runden)`
                  : state.fuel_save_model_source === 'blended'
                    ? `Teil-kalibriert (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(3)} s/% • ${state.fuel_save_samples_count ?? 0} Runden)`
                    : `Faustformel (~${(state.fuel_save_sec_per_pct ?? 0.05).toFixed(2)} s/% • lernt ab 4 variierenden Runden)`}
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
                    Live-Hochrechnung: <strong>{state.live_lap_fuel_projected_l.toFixed(1)} L/R</strong> (
                    {(state.fuel_corridor_delta_l ?? 0) > 0 ? '+' : ''}
                    {(state.fuel_corridor_delta_l ?? 0).toFixed(1)} L)
                  </span>
                  <span className="font-bold uppercase text-[10px]">
                    {state.fuel_corridor_status === 'over'
                      ? 'ZU HOCH — MEHR SPAREN'
                      : state.fuel_corridor_status === 'under'
                        ? 'UNTER ZIEL — LUFT FÜR TEMPO'
                        : 'IM KORRIDOR ✓'}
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
              Abstände &amp; Verkehr
            </h2>
            <span className="text-[10px] text-slate-400">Live-Gaps &amp; Trend/Runde</span>
          </div>

          {/* Car Ahead */}
          <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <ArrowUp className="w-3.5 h-3.5 text-emerald-400" /> Vordermann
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
                {state.car_ahead_name || 'Freie Strecke'}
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
                  ? `▲ Du holst ${Math.abs(state.gap_ahead_trend_s).toFixed(2)}s pro Runde auf`
                  : `▼ Abstand wächst um +${state.gap_ahead_trend_s.toFixed(2)}s/Runde`}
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
                <ArrowDown className="w-3.5 h-3.5 text-amber-400" /> Hintermann
              </span>
              <div className="flex items-center gap-1.5">
                {state.faster_car_behind && (
                  <span className="px-1.5 py-0.5 rounded bg-blue-500 text-white text-[10px] font-bold flex items-center gap-1">
                    <ShieldAlert className="w-3 h-3" /> SCHNELLERES AUTO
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
                {state.car_behind_name || 'Niemand direkt dahinter'}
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
                  ? `⚠ Kommt ${Math.abs(state.gap_behind_trend_s).toFixed(2)}s pro Runde näher`
                  : `✓ Du setzt dich um +${state.gap_behind_trend_s.toFixed(2)}s/Runde ab`}
              </div>
            )}
          </div>

          <p className="text-[11px] text-slate-500">
            Im Rennmodus gibt der Boxenfunk <strong>keine Fahrstil-Tipps</strong>, sondern meldet nur akute Flaggen/schnelle Autos sofort sowie Abstände &amp; Strategie nach Zieldurchfahrt.
          </p>
        </div>

        {/* Card 3: 4-Wheel Tyre & Pressure Strategy */}
        <div className="bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col justify-between space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Wrench className="w-4 h-4 text-cyan-400" />
              Reifen- &amp; Druckstrategie
            </h2>
            <span className="text-[10px] font-mono text-slate-400">
              {state.tyre_compound || 'Slicks'}
              {state.tyre_pressure_available !== false
                ? ` • Ziel ${state.config.target_tyre_psi.toFixed(1)} PSI`
                : ' • nur Temperatur'}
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
                        ? 'Verschleiß n. v.'
                        : w.wear_pct > 0
                          ? `${w.wear_pct.toFixed(0)}% Rest`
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
              Stopp-Druckkorrektur: {state.pressure_adjustments.join(' • ')}
            </div>
          )}

          {/* Pace-Based Tyre Degradation Meter (crucial for GT7 & endurance stints) */}
          <div className="p-2.5 rounded-lg bg-carbon-950 border border-carbon-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div>
              <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                Pace-Verschleiß (Stint-Runde {state.stint_laps ?? 0})
              </span>
              <span className="font-mono text-slate-200">
                {(state.stint_laps ?? 0) >= 3
                  ? `+${(state.tyre_deg_delta_s ?? 0).toFixed(2)}s/R vs Basis (~+${(state.tyre_deg_rate_s_per_lap ?? 0).toFixed(2)}s/R Abbau)`
                  : 'Sammelt Stint-Basispace (ab Runde 3)'}
              </span>
              {(state.filtered_outliers_count ?? 0) > 0 && (
                <span className="block text-[10px] text-amber-300/90 mt-0.5">
                  {state.filtered_outliers_count} Ausreißer / Dreher / Boxenrunde(n) sauber herausgefiltert
                </span>
              )}
            </div>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                state.tyre_deg_status === 'cliff'
                  ? 'bg-rose-500/20 text-rose-300 border border-rose-500/50'
                  : state.tyre_deg_status === 'gradual'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                    : state.tyre_deg_status === 'fresh'
                      ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/40'
                      : 'bg-carbon-800 text-slate-400 border border-carbon-700'
              }`}
            >
              {state.tyre_deg_status === 'cliff'
                ? 'REIFEN-CLIFF!'
                : state.tyre_deg_status === 'gradual'
                  ? 'BAUT AB'
                  : state.tyre_deg_status === 'fresh'
                    ? 'FRISCH / STABIL'
                    : 'ERMITTLE'}
            </span>
          </div>
        </div>
      </div>

      {/* AI Chief Strategist Panel: Hands-Free Auto Plan A / B / C */}
      <div className="bg-carbon-900 border border-violet-500/30 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-violet-500/20 border border-violet-500/40 flex items-center justify-center">
              <Bot className="w-4 h-4 text-violet-300" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">
                  KI-Taktikberater — Plan A / B / C
                </h2>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                    state.config.auto_tactics_enabled
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : 'bg-carbon-800 text-slate-400 border-carbon-700'
                  }`}
                >
                  {state.config.auto_tactics_enabled ? 'AUTO-BETRIEB AKTIV (HANDS-FREE)' : 'AUTO AUS'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                {state.last_tactical_trigger
                  ? `Letztes Update (${state.last_tactical_updated_at}): ${state.last_tactical_trigger}`
                  : 'Aktualisiert im Rennen vollautomatisch: Runde 2, Boxenfenster (≤4 R), FCY, alle 5 Runden oder per Lenkrad-Taste „RequestStrategyUpdate“.'}
                {activeTacticalPlan ? ` • ${activeTacticalPlan.model_used}` : ''}
              </p>
            </div>
          </div>

          {canEdit && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowManualTactics((v) => !v)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-slate-100 transition"
              >
                {showManualTactics ? 'Co-Pilot ausblenden' : 'Co-Pilot / Manuell'}
              </button>
              <button
                type="button"
                disabled={loadingTactics}
                onClick={() => runTacticalAdvisor(tacticNote, false)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-violet-500 text-white hover:bg-violet-400 disabled:opacity-40 transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {loadingTactics ? 'Berechne...' : 'Jetzt aktualisieren'}
              </button>
            </div>
          )}
        </div>

        {/* Optional Co-Pilot / Manual Override Controls (hidden by default for clean hands-free Pitwall) */}
        {showManualTactics && (
          <div className="p-3 rounded-lg bg-carbon-950/70 border border-carbon-800 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] text-slate-400">
                Optional für Co-Pilot am Tablet oder Trocken-Test (im Rennen nicht nötig):
              </span>
              <button
                type="button"
                disabled={loadingTactics || !geminiConfigured}
                onClick={() => runTacticalAdvisor(tacticNote, true)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[11px] font-semibold bg-amber-500/20 text-amber-200 border border-amber-500/40 hover:bg-amber-500/30 disabled:opacity-40 transition"
              >
                <Volume2 className="w-3 h-3" />
                Empfehlung vorlesen
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {TACTICAL_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  disabled={loadingTactics}
                  onClick={() => {
                    setTacticNote(p.note)
                    runTacticalAdvisor(p.note, false)
                  }}
                  className="px-2.5 py-1 rounded-md text-[11px] bg-carbon-800 border border-carbon-700 text-slate-300 hover:border-violet-400 hover:text-violet-200 disabled:opacity-40 transition"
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
                placeholder="Was-wäre-wenn Frage (z. B. 'P4 war an der Box', 'Wetter wird feucht')..."
                className="flex-1 bg-carbon-900 border border-carbon-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-violet-400"
              />
              <button
                type="submit"
                disabled={loadingTactics}
                className="px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-violet-400 disabled:opacity-40 transition"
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
                    <strong>Chefstratege ({activeTacticalPlan.recommended_plan}):</strong> „{activeTacticalPlan.radio_summary}“
                  </span>
                </span>
                {activeTacticalPlan.audio_url && (
                  <audio ref={tacticAudioRef} controls src={activeTacticalPlan.audio_url} className="h-7 w-full sm:w-64" />
                )}
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
              {activeTacticalPlan.variants.map((v) => {
                const riskCls =
                  v.risk_level === 'Niedrig'
                    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                    : v.risk_level === 'Hoch'
                      ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                      : 'bg-amber-500/20 text-amber-300 border-amber-500/40'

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
                              <CheckCircle2 className="w-3 h-3" /> EMPFOHLEN
                            </span>
                          )}
                        </div>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border ${riskCls}`}>
                          Risiko: {v.risk_level}
                        </span>
                      </div>

                      <div className="text-sm font-bold text-slate-100">{v.title}</div>

                      <div className="grid grid-cols-2 gap-1.5 text-[11px] font-mono tabular-nums">
                        <div className="p-1.5 rounded bg-carbon-900 border border-carbon-800">
                          <span className="text-[9px] text-slate-500 block">BOXENFENSTER</span>
                          <span className="text-slate-100 font-semibold">{v.pit_window}</span>
                        </div>
                        <div className="p-1.5 rounded bg-carbon-900 border border-carbon-800">
                          <span className="text-[9px] text-slate-500 block">NACHTANKEN</span>
                          <span className="text-amber-300 font-semibold">
                            {v.refuel_l > 0 ? `+${v.refuel_l.toFixed(1)} L` : '0 L'}
                          </span>
                        </div>
                      </div>

                      <div className="text-[11px] text-cyan-200 bg-carbon-900 border border-carbon-800 rounded px-2 py-1">
                        <strong>Reifen:</strong> {v.tyre_action}
                      </div>

                      <p className="text-xs text-slate-300 leading-relaxed">{v.rationale}</p>
                    </div>

                    <div className="pt-2 border-t border-carbon-800 text-[11px] text-slate-400">
                      <strong className="text-slate-300">Wann wählen:</strong> {v.trigger_condition}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-500 bg-carbon-950/60 border border-carbon-800 rounded-lg p-3">
            Sobald du im Rennen Runde 2 abschließt (oder unten ein Test-Szenario startest und auf „Jetzt aktualisieren“ klickst), erscheinen hier automatisch deine 3 Strategie-Varianten.
          </div>
        )}
      </div>

      {/* Bottom Row: Optional Race Settings (Driver only) + Live Radio Log */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Optional Strategy Settings */}
        {canEdit && (
        <div className="xl:col-span-5 bg-carbon-900 border border-carbon-700 rounded-xl p-4 space-y-3 text-xs">
          <div className="font-bold text-slate-100">Strategie-Optionen (Renndistanz kommt automatisch aus SimHub)</div>

          <div>
            <div className="text-[11px] text-slate-400 mb-1.5">
              Renndistanz-Quelle (Override nur nötig, falls z. B. GT7 keine Restzeit sendet):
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
                  {m} Min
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
                  {laps} Runden
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                Pflicht-Boxenstopps (z. B. GT7 Daily C)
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
                    {cnt === 0 ? 'Keine' : `${cnt}×`}
                  </button>
                ))}
              </div>
              {(state.config.mandatory_pit_stops ?? 0) > 0 && (
                <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                  <span>
                    Absolviert: <strong className="text-cyan-300">{state.pit_stops_completed ?? 0}</strong> /{' '}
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
              <label className="block text-[11px] text-slate-400 mb-1">Boxenstopp-Zeitverlust (s)</label>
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
                Pflicht-Reifenwechsel
              </label>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Sprit-Reserve (Runden)</label>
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
              <label className="block text-[11px] text-slate-400 mb-1">Ziel-Reifendruck (PSI)</label>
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

          <div className="space-y-1.5 pt-1">
            <label className="flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={state.config.urgent_flag_radio_enabled}
                onChange={(e) => updateCfg({ urgent_flag_radio_enabled: e.target.checked })}
                className="rounded border-carbon-600 bg-carbon-950 text-cyan-400"
              />
              Akute Warnungen (Gelbe/Blaue Flagge, FCY) sofort per Boxenfunk ansagen
            </label>
            <label className="flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={state.config.auto_tactics_enabled}
                onChange={(e) => updateCfg({ auto_tactics_enabled: e.target.checked })}
                className="rounded border-carbon-600 bg-carbon-950 text-violet-400"
              />
              KI-Taktikberater (Plan A/B/C) vollautomatisch im Rennen auslösen
            </label>
          </div>
        </div>
        )}

        {/* Race Radio Log + Offline Demo Tester */}
        <div className={`${canEdit ? 'xl:col-span-7' : 'xl:col-span-12'} bg-carbon-900 border border-carbon-700 rounded-xl p-4 flex flex-col space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-bold text-slate-100 flex items-center gap-1.5">
              <Radio className="w-4 h-4 text-amber-400" />
              Rennfunk-Protokoll {canEdit ? '& Szenario-Test' : '(Live)'}
            </div>
            {canEdit && (
            <div className="flex flex-wrap gap-1.5">
              {[
                { id: 'pit_window', label: 'Boxenfenster' },
                { id: 'box_now', label: 'BOX NOW' },
                { id: 'fuel_save', label: 'Fuel-Save' },
                { id: 'yellow_flag', label: 'Gelbe Flagge' },
                { id: 'blue_flag', label: 'Blaue Flagge' },
              ].map((s) => (
                <button
                  key={s.id}
                  disabled={simulating !== null}
                  onClick={() => runSimulation(s.id, true)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] bg-carbon-800 border border-carbon-700 text-slate-200 hover:border-amber-400 hover:text-amber-300 disabled:opacity-40 transition"
                  title="Simuliert dieses Rennszenario inkl. Boxenfunk"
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
                Noch keine Rennfunk-Meldungen. Klicke oben auf ein Test-Szenario oder starte ein Rennen in SimHub.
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
                      {a.title} {a.urgent && <span className="text-[9px] px-1 rounded bg-white/10 ml-1">SOFORT</span>}
                    </div>
                    <div className="italic opacity-90 mt-0.5">„{a.radio_script}“</div>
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
