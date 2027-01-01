import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  CloudDrizzle,
  CloudRain,
  Flag,
  Maximize2,
  Minimize2,
  RefreshCw,
  Sun,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import { api, shortGameBadge } from '../api'
import { useI18n } from '../i18n'
import type { RaceConfig, RaceStrategyState } from '../types'
import { TyreCompoundSelector, type TyreCompoundKey } from './TyreCompoundSelector'

interface Props {
  canEdit: boolean
  activeSimGame: string
  radioEnabled: boolean
  radioMutedByWheel: boolean
  onToggleRadio: (enabled: boolean) => Promise<void> | void
  onCloseBoard: () => void
}

type WeatherKey = 'auto' | 'dry' | 'damp' | 'wet'

interface FlashState {
  id: string
  seq: number
  color: string
  glow: string
}

const PLAN_CODES = ['A', 'B', 'C'] as const

function normalizePlanCode(raw?: string | null): 'A' | 'B' | 'C' | '' {
  if (!raw) return ''
  const upper = raw.trim().toUpperCase()
  if (upper === 'A' || upper.endsWith(' A') || upper.startsWith('PLAN A')) return 'A'
  if (upper === 'B' || upper.endsWith(' B') || upper.startsWith('PLAN B')) return 'B'
  if (upper === 'C' || upper.endsWith(' C') || upper.startsWith('PLAN C')) return 'C'
  return ''
}

function normalizeWeatherKey(raw?: RaceConfig['weather_override']): WeatherKey {
  if (raw === 'dry') return 'dry'
  if (raw === 'damp') return 'damp'
  if (raw === 'wet' || raw === 'heavy_rain') return 'wet'
  return 'auto'
}

export const ButtonBoardView: React.FC<Props> = ({
  canEdit,
  activeSimGame,
  radioEnabled,
  radioMutedByWheel,
  onToggleRadio,
  onCloseBoard,
}) => {
  const { tr } = useI18n()
  const [raceState, setRaceState] = useState<RaceStrategyState | null>(null)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [flash, setFlash] = useState<FlashState | null>(null)
  const [tyreFlash, setTyreFlash] = useState<{ compound: TyreCompoundKey; seq: number } | null>(null)
  const [isFullscreen, setIsFullscreen] = useState<boolean>(() => Boolean(document.fullscreenElement))
  const [viewport, setViewport] = useState(() => ({
    w: typeof window !== 'undefined' ? window.innerWidth : 1024,
    h: typeof window !== 'undefined' ? window.innerHeight : 600,
  }))
  const [manualTyreOverride, setManualTyreOverride] = useState<boolean | null>(null)
  const lastTapRef = useRef<Record<string, number>>({})

  useEffect(() => {
    const onResize = () => setViewport({ w: window.innerWidth, h: window.innerHeight })
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement))
    window.addEventListener('resize', onResize)
    document.addEventListener('fullscreenchange', onFsChange)
    return () => {
      window.removeEventListener('resize', onResize)
      document.removeEventListener('fullscreenchange', onFsChange)
    }
  }, [])

  const fetchState = useCallback(async () => {
    try {
      const st = await api.getRaceState()
      setRaceState(st)
    } catch {
      // ignore transient polling errors
    }
  }, [])

  useEffect(() => {
    fetchState()
    const id = window.setInterval(fetchState, 2500)
    return () => window.clearInterval(id)
  }, [fetchState])

  const isTablet = viewport.w >= 768 && viewport.h >= 480
  const isLandscape = viewport.w > viewport.h

  const effectiveGame = (
    activeSimGame ||
    raceState?.game ||
    raceState?.config?.preflight_game ||
    ''
  ).trim()
  const isGT7 = /gt7|gran\s*turismo/i.test(effectiveGame)
  const showTyres = manualTyreOverride !== null ? manualTyreOverride : isGT7

  const pitConfirmed = Boolean(raceState?.pit_confirmed)
  const currentWeather = normalizeWeatherKey(raceState?.config?.weather_override)
  const currentTyre: TyreCompoundKey =
    (raceState?.config?.tyre_compound_override as TyreCompoundKey) || 'auto'
  const allowedTyres = raceState?.config?.allowed_tyre_compounds
  const effectiveRadioOn = radioEnabled && !radioMutedByWheel

  const activePlanCode = useMemo(() => {
    const selected = normalizePlanCode(raceState?.selected_plan_code)
    if (selected) return selected
    return normalizePlanCode(raceState?.latest_tactical_plan?.recommended_plan)
  }, [raceState?.selected_plan_code, raceState?.latest_tactical_plan?.recommended_plan])

  const planLookup = useMemo(() => {
    const map: Record<'A' | 'B' | 'C', { title: string; sub: string; rawCode: string }> = {
      A: { title: 'Plan A', sub: tr('Primär-Strategie', 'Primary strategy'), rawCode: 'Plan A' },
      B: { title: 'Plan B', sub: tr('Alternative', 'Alternative'), rawCode: 'Plan B' },
      C: { title: 'Plan C', sub: tr('Reaktion / Save', 'Reaction / Save'), rawCode: 'Plan C' },
    }
    const variants = raceState?.latest_tactical_plan?.variants || []
    for (const v of variants) {
      const code = normalizePlanCode(v.plan_code)
      if (!code) continue
      const cleanTitle = v.title.replace(/^Plan\s+[ABC]\s*[:\-–—]?\s*/i, '').trim()
      map[code] = {
        title: cleanTitle || `Plan ${code}`,
        sub: v.pit_window || v.tyre_action || map[code].sub,
        rawCode: v.plan_code || `Plan ${code}`,
      }
    }
    return map
  }, [raceState?.latest_tactical_plan?.variants, tr])

  const weatherOptions = useMemo(
    () => [
      {
        code: 'auto' as const,
        label: 'AUTO',
        sub: tr('Sensorik', 'Auto Sensors'),
        icon: Sun,
        activeCls: 'bg-cyan-500/15 border-cyan-400 text-cyan-200',
        flashColor: '#22d3ee',
        flashGlow: 'rgba(34,211,238,0.55)',
      },
      {
        code: 'dry' as const,
        label: tr('TROCKEN', 'DRY'),
        sub: 'Slicks',
        icon: Sun,
        activeCls: 'bg-emerald-500/15 border-emerald-400 text-emerald-200',
        flashColor: '#34d399',
        flashGlow: 'rgba(52,211,153,0.55)',
      },
      {
        code: 'damp' as const,
        label: tr('FEUCHT', 'DAMP'),
        sub: 'Inter (IM)',
        icon: CloudDrizzle,
        activeCls: 'bg-amber-500/15 border-amber-400 text-amber-200',
        flashColor: '#f59e0b',
        flashGlow: 'rgba(245,158,11,0.55)',
      },
      {
        code: 'wet' as const,
        label: tr('REGEN', 'WET'),
        sub: 'Full Wet',
        icon: CloudRain,
        activeCls: 'bg-sky-500/15 border-sky-400 text-sky-200',
        flashColor: '#38bdf8',
        flashGlow: 'rgba(56,189,248,0.55)',
      },
    ],
    [tr]
  )

  const canTap = (id: string, cooldownMs = 450): boolean => {
    if (!canEdit) return false
    const now = Date.now()
    const prev = lastTapRef.current[id] || 0
    if (now - prev < cooldownMs) return false
    lastTapRef.current[id] = now
    return true
  }

  const triggerAck = (id: string, color: string, glow: string) => {
    try {
      if (typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function') {
        navigator.vibrate([35, 45, 35])
      }
    } catch {
      // ignore unsupported vibration
    }
    setFlash((prev) => ({
      id,
      seq: (prev?.seq || 0) + 1,
      color,
      glow,
    }))
  }

  const flashProps = (id: string) => {
    const active = flash?.id === id
    return {
      key: active ? `${id}-${flash.seq}` : id,
      className: active ? 'animate-button-ack' : '',
      style: active
        ? ({
            '--ack-flash-color': flash.color,
            '--ack-flash-glow': flash.glow,
          } as React.CSSProperties)
        : undefined,
    }
  }

  const handlePitConfirm = async () => {
    if (!canTap('pit')) return
    const next = !pitConfirmed
    triggerAck(
      'pit',
      next ? '#34d399' : '#22d3ee',
      next ? 'rgba(52,211,153,0.65)' : 'rgba(34,211,238,0.55)'
    )
    setBusyAction('pit')
    try {
      const res = await api.setPitConfirm(next, true)
      setRaceState(res.state)
    } catch {
      await fetchState()
    } finally {
      setBusyAction(null)
    }
  }

  const useDirectLayout = isTablet || !showTyres

  const handleSelectWeather = async (code: WeatherKey) => {
    if (!canTap(`weather-${code}`)) return
    const opt = weatherOptions.find((w) => w.code === code) || weatherOptions[0]
    triggerAck(useDirectLayout ? `weather-${code}` : 'weather-cycle', opt.flashColor, opt.flashGlow)
    setBusyAction('weather')
    try {
      const updated = await api.updateRaceConfig({ weather_override: code })
      setRaceState(updated)
    } catch {
      await fetchState()
    } finally {
      setBusyAction(null)
    }
  }

  const handleCycleWeather = () => {
    const idx = weatherOptions.findIndex((w) => w.code === currentWeather)
    const next = weatherOptions[(idx + 1) % weatherOptions.length]
    void handleSelectWeather(next.code)
  }

  const handleToggleMute = async () => {
    if (!canTap('mute')) return
    const next = !effectiveRadioOn
    triggerAck(
      'mute',
      next ? '#34d399' : '#f59e0b',
      next ? 'rgba(52,211,153,0.55)' : 'rgba(245,158,11,0.6)'
    )
    await onToggleRadio(next)
  }

  const handleSelectPlan = async (code: 'A' | 'B' | 'C') => {
    if (!canTap(`plan-${code}`)) return
    const info = planLookup[code]
    triggerAck(`plan-${code}`, '#22d3ee', 'rgba(34,211,238,0.65)')
    setBusyAction(`plan-${code}`)
    try {
      const res = await api.selectTacticalPlan(info.rawCode, info.title, true)
      setRaceState(res.state)
    } catch {
      await fetchState()
    } finally {
      setBusyAction(null)
    }
  }

  const handleRefreshStrategy = async () => {
    if (!canTap('strat-refresh', 1500)) return
    triggerAck('strat-refresh', '#22d3ee', 'rgba(34,211,238,0.65)')
    setBusyAction('strat-refresh')
    try {
      await api.generateTacticalPlans('', true)
      await fetchState()
    } catch {
      // ignore
    } finally {
      setBusyAction(null)
    }
  }

  const handleSelectTyre = async (next: TyreCompoundKey) => {
    if (!canTap('tyre', 300)) return
    try {
      if (typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function') {
        navigator.vibrate([35, 45, 35])
      }
    } catch {
      // ignore
    }
    setTyreFlash((prev) => ({ compound: next, seq: (prev?.seq || 0) + 1 }))
    setBusyAction('tyre')
    try {
      const updated = await api.updateRaceConfig({ tyre_compound_override: next })
      setRaceState(updated)
    } catch {
      await fetchState()
    } finally {
      setBusyAction(null)
    }
  }

  const handleToggleFullscreen = async () => {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen()
      } else {
        await document.exitFullscreen()
      }
    } catch {
      // ignore unsupported fullscreen (e.g. iOS Safari)
    }
  }

  const activeWeatherOpt = weatherOptions.find((w) => w.code === currentWeather) || weatherOptions[0]
  const ActiveWeatherIcon = activeWeatherOpt.icon

  const pitFp = flashProps('pit')
  const muteFp = flashProps('mute')
  const weatherCycleFp = flashProps('weather-cycle')
  const stratRefreshFp = flashProps('strat-refresh')

  return (
    <div className="h-[100dvh] max-h-[100dvh] w-full bg-carbon-950 text-slate-100 flex flex-col overflow-hidden select-none touch-manipulation overscroll-none">
      {/* Compact Top Status Header (h-11, zero wrap, zero scroll) */}
      <header className="h-11 px-2.5 sm:px-3.5 bg-carbon-900 border-b border-carbon-800 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[11px] font-bold tracking-wide shrink-0">
            {effectiveGame ? shortGameBadge(effectiveGame) : 'SIM'}
          </span>
          <span className="font-mono text-xs font-bold tabular-nums text-slate-200 truncate">
            {raceState && raceState.position > 0 ? `P${raceState.position}` : 'P—'}
            {' · '}
            {tr('R', 'L')}
            {raceState?.current_lap ?? 0}
            {raceState?.fuel_l != null && raceState.fuel_l > 0 ? ` · ${raceState.fuel_l.toFixed(1)}L` : ''}
            {activePlanCode ? (
              <>
                {' · '}
                <span className="text-cyan-300">Plan {activePlanCode}</span>
              </>
            ) : null}
          </span>
          {!canEdit && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 text-[10px] font-semibold shrink-0">
              {tr('Nur Lesen', 'Read-Only')}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setManualTyreOverride(!showTyres)}
            className={`px-2.5 py-1 rounded-md text-[11px] font-semibold border transition ${
              showTyres
                ? 'bg-cyan-500/15 border-cyan-400 text-cyan-200'
                : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
            }`}
            title={tr('Reifenleiste ein-/ausblenden', 'Show/hide tyre selector bar')}
          >
            {tr('Reifen', 'Tyres')}: {showTyres ? tr('EIN', 'ON') : tr('AUS', 'OFF')}
          </button>
          <button
            type="button"
            onClick={handleToggleFullscreen}
            className="w-8 h-8 rounded-md bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 flex items-center justify-center transition"
            title={isFullscreen ? tr('Vollbild beenden', 'Exit fullscreen') : tr('Vollbild', 'Fullscreen')}
          >
            {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={onCloseBoard}
            className="w-8 h-8 rounded-md bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 flex items-center justify-center transition"
            title={tr('Zurück zum Dashboard', 'Back to dashboard')}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Scroll-Free Main Touch Area */}
      <main
        className="flex-1 min-h-0 p-2.5 sm:p-3 flex flex-col gap-2.5 overflow-hidden"
        style={{ paddingBottom: 'max(0.625rem, env(safe-area-inset-bottom))' }}
      >
        {(isTablet && isLandscape) || (!showTyres && isLandscape) ? (
          /* TABLET LANDSCAPE & SMARTPHONE LANDSCAPE (NO TYRES): Direct selection for Weather (4 tiles) + Plan A/B/C Override + Large Pit Confirm & Mute */
          <div
            className={`flex-1 min-h-0 grid gap-2 md:gap-2.5 overflow-hidden ${
              showTyres ? 'grid-rows-[0.78fr_1.1fr_0.72fr]' : 'grid-rows-[0.78fr_1.22fr]'
            }`}
          >
            {/* Row 1: PIT CONFIRM (2/3) + FUNK MUTE (1/3) */}
            <div className="min-h-0 grid grid-cols-3 gap-2 md:gap-2.5">
              <button
                key={pitFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handlePitConfirm}
                style={pitFp.style}
                className={`col-span-2 rounded-2xl border-2 p-2 md:p-3 flex flex-col items-center justify-center text-center gap-0.5 md:gap-1 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  pitConfirmed
                    ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                    : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                } ${pitFp.className}`}
              >
                <span className="inline-flex items-center gap-1.5 text-[10px] md:text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  <Flag className="w-3 h-3 md:w-3.5 md:h-3.5" />
                  {tr('Boxenstopp', 'Pit Stop')}
                </span>
                <span className="text-2xl md:text-3xl font-black tracking-tight leading-tight">
                  {pitConfirmed ? tr('BOX BESTÄTIGT', 'PIT CONFIRMED') : 'PIT CONFIRM'}
                </span>
                <span className="text-[11px] md:text-xs text-slate-400 leading-tight">
                  {pitConfirmed
                    ? tr('Boxencrew bereit · Tippen zum Abbrechen', 'Pit crew ready · Tap to cancel')
                    : tr('Antippen zum Anmelden', 'Tap to confirm pit stop')}
                </span>
              </button>

              <button
                key={muteFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handleToggleMute}
                style={muteFp.style}
                className={`rounded-2xl border-2 p-2 md:p-3 flex flex-col items-center justify-center text-center gap-0.5 md:gap-1 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  effectiveRadioOn
                    ? 'bg-carbon-800 border-carbon-600 text-emerald-300 hover:border-cyan-400/70'
                    : 'bg-amber-500/20 border-amber-400 text-amber-200'
                } ${muteFp.className}`}
              >
                <span className="inline-flex items-center gap-1.5 text-[10px] md:text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  {effectiveRadioOn ? <Volume2 className="w-3 h-3 md:w-3.5 md:h-3.5" /> : <VolumeX className="w-3 h-3 md:w-3.5 md:h-3.5" />}
                  {tr('Boxenfunk', 'Pit Radio')}
                </span>
                <span className="text-xl md:text-2xl font-black tracking-tight leading-tight">
                  {effectiveRadioOn ? tr('FUNK EIN', 'RADIO ON') : tr('STUMM', 'MUTED')}
                </span>
                <span className="text-[11px] md:text-xs text-slate-400 leading-tight">
                  {effectiveRadioOn ? tr('Tippen für Stumm', 'Tap to mute') : tr('Tippen für EIN', 'Tap to unmute')}
                </span>
              </button>
            </div>

            {/* Row 2: Direct Weather (2x2) + Direct Strategy Plan Override (A / B / C + Update) */}
            <div className="min-h-0 grid grid-cols-2 gap-2 md:gap-2.5">
              {/* Direct Weather 2x2 */}
              <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2 md:p-2.5 flex flex-col gap-1.5 md:gap-2 min-h-0">
                <div className="flex items-center justify-between px-1 shrink-0">
                  <span className="text-[10px] md:text-[11px] uppercase tracking-widest font-bold text-slate-400">
                    {tr('Wetter · Direktanwahl', 'Weather · Direct Select')}
                  </span>
                  <span className="text-[10px] md:text-[11px] font-mono text-cyan-300">{activeWeatherOpt.label}</span>
                </div>
                <div className="flex-1 min-h-0 grid grid-cols-2 gap-1.5 md:gap-2">
                  {weatherOptions.map((w) => {
                    const Icon = w.icon
                    const isActive = currentWeather === w.code
                    const fp = flashProps(`weather-${w.code}`)
                    return (
                      <button
                        key={fp.key}
                        type="button"
                        disabled={!canEdit}
                        onClick={() => handleSelectWeather(w.code)}
                        style={fp.style}
                        className={`rounded-xl border-2 px-2 py-1 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                          isActive
                            ? w.activeCls
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        } ${fp.className}`}
                      >
                        <Icon className="w-3.5 h-3.5 md:w-4 md:h-4 shrink-0 opacity-85" />
                        <span className="text-sm md:text-base font-black tracking-tight leading-tight">{w.label}</span>
                        <span className="text-[10px] md:text-[11px] text-slate-400 leading-tight">{w.sub}</span>
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* Direct Strategy Override (Plan A / B / C + Refresh) */}
              <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2 md:p-2.5 flex flex-col gap-1.5 md:gap-2 min-h-0">
                <div className="flex items-center justify-between px-1 shrink-0">
                  <span className="text-[10px] md:text-[11px] uppercase tracking-widest font-bold text-slate-400 truncate">
                    {tr('Strategie · Plan', 'Strategy · Plan')}
                  </span>
                  <button
                    key={stratRefreshFp.key}
                    type="button"
                    disabled={!canEdit || busyAction === 'strat-refresh'}
                    onClick={handleRefreshStrategy}
                    style={stratRefreshFp.style}
                    className={`inline-flex items-center gap-1.5 px-3 md:px-4 py-1.5 md:py-2 rounded-lg bg-carbon-800 border border-carbon-600 text-xs md:text-sm font-bold text-cyan-300 hover:border-cyan-400 transition disabled:opacity-50 shrink-0 ${stratRefreshFp.className}`}
                  >
                    <RefreshCw className={`w-3.5 h-3.5 md:w-4 md:h-4 ${busyAction === 'strat-refresh' ? 'animate-spin' : ''}`} />
                    {tr('Update', 'Update')}
                  </button>
                </div>
                <div className="flex-1 min-h-0 grid grid-cols-3 gap-1.5 md:gap-2">
                  {PLAN_CODES.map((code) => {
                    const info = planLookup[code]
                    const isActive = activePlanCode === code
                    const fp = flashProps(`plan-${code}`)
                    return (
                      <button
                        key={fp.key}
                        type="button"
                        disabled={!canEdit}
                        onClick={() => handleSelectPlan(code)}
                        style={fp.style}
                        className={`rounded-xl border-2 p-2 md:p-2.5 flex flex-col items-center justify-center text-center gap-1 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                          isActive
                            ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        } ${fp.className}`}
                      >
                        <span
                          className={`text-[9px] md:text-[10px] uppercase font-bold ${
                            isActive ? 'text-cyan-300' : 'text-slate-400'
                          }`}
                        >
                          {isActive ? tr('● AKTIV', '● ACTIVE') : tr('Wählen', 'Select')}
                        </span>
                        <span className="text-lg md:text-2xl font-black leading-tight">PLAN {code}</span>
                        <span className="text-xs md:text-sm font-semibold text-slate-200 line-clamp-2 leading-snug max-w-full">
                          {info.title}
                        </span>
                        <span className="hidden md:block text-xs text-slate-300/80 line-clamp-1 max-w-full">{info.sub}</span>
                      </button>
                    )
                  })}
                </div>
              </div>
            </div>

            {/* Row 3 (Tablet Landscape): Large proportional Motorsport Tyre Bar when enabled (GT7 default ON) */}
            {showTyres && (
              <div className="min-h-0">
                <TyreCompoundSelector
                  value={currentTyre}
                  onChange={(next) => {
                    if (canEdit) void handleSelectTyre(next)
                  }}
                  allowedCompounds={allowedTyres}
                  gridClassName="grid-cols-6"
                  size="tile"
                  ackFlash={tyreFlash}
                />
              </div>
            )}
          </div>
        ) : isTablet ? (
          /* TABLET PORTRAIT: 4-tier (or 3-tier without tyres) square-proportioned layout */
          <div
            className={`flex-1 min-h-0 grid gap-2.5 overflow-hidden ${
              showTyres ? 'grid-rows-[0.65fr_0.75fr_1.05fr_1.25fr]' : 'grid-rows-[0.82fr_0.92fr_1.26fr]'
            }`}
          >
            {/* Tier 1: PIT CONFIRM (2/3) + FUNK MUTE (1/3) */}
            <div className="min-h-0 grid grid-cols-3 gap-2.5">
              <button
                key={pitFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handlePitConfirm}
                style={pitFp.style}
                className={`col-span-2 rounded-2xl border-2 p-3 flex flex-col items-center justify-center text-center gap-1 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  pitConfirmed
                    ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                    : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                } ${pitFp.className}`}
              >
                <span className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  <Flag className="w-3.5 h-3.5" />
                  {tr('Boxenstopp', 'Pit Stop')}
                </span>
                <span className="text-3xl font-black tracking-tight leading-tight">
                  {pitConfirmed ? tr('BOX BESTÄTIGT', 'PIT CONFIRMED') : 'PIT CONFIRM'}
                </span>
                <span className="text-xs text-slate-400 leading-tight">
                  {pitConfirmed
                    ? tr('Boxencrew bereit · Tippen zum Abbrechen', 'Pit crew ready · Tap to cancel')
                    : tr('Antippen zum Anmelden', 'Tap to confirm pit stop')}
                </span>
              </button>

              <button
                key={muteFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handleToggleMute}
                style={muteFp.style}
                className={`rounded-2xl border-2 p-3 flex flex-col items-center justify-center text-center gap-1 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  effectiveRadioOn
                    ? 'bg-carbon-800 border-carbon-600 text-emerald-300 hover:border-cyan-400/70'
                    : 'bg-amber-500/20 border-amber-400 text-amber-200'
                } ${muteFp.className}`}
              >
                <span className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  {effectiveRadioOn ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
                  {tr('Boxenfunk', 'Pit Radio')}
                </span>
                <span className="text-2xl font-black tracking-tight leading-tight">
                  {effectiveRadioOn ? tr('FUNK EIN', 'RADIO ON') : tr('STUMM', 'MUTED')}
                </span>
                <span className="text-xs text-slate-400 leading-tight">
                  {effectiveRadioOn ? tr('Tippen für Stumm', 'Tap to mute') : tr('Tippen für EIN', 'Tap to unmute')}
                </span>
              </button>
            </div>

            {/* Tier 2: Weather Direct Select (4x1 square tiles across full width) */}
            <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2.5 flex flex-col gap-2 min-h-0">
              <div className="flex items-center justify-between px-1 shrink-0">
                <span className="text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  {tr('Wetter · Direktanwahl', 'Weather · Direct Select')}
                </span>
                <span className="text-xs font-mono text-cyan-300">{activeWeatherOpt.label}</span>
              </div>
              <div className="flex-1 min-h-0 grid grid-cols-4 gap-2">
                {weatherOptions.map((w) => {
                  const Icon = w.icon
                  const isActive = currentWeather === w.code
                  const fp = flashProps(`weather-${w.code}`)
                  return (
                    <button
                      key={fp.key}
                      type="button"
                      disabled={!canEdit}
                      onClick={() => handleSelectWeather(w.code)}
                      style={fp.style}
                      className={`rounded-xl border-2 px-2 py-1.5 flex flex-col items-center justify-center text-center gap-1 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                        isActive
                          ? w.activeCls
                          : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                      } ${fp.className}`}
                    >
                      <Icon className="w-5 h-5 shrink-0 opacity-85" />
                      <span className="text-lg font-black tracking-tight leading-tight">{w.label}</span>
                      <span className="text-xs text-slate-400 leading-tight">{w.sub}</span>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Tier 3: Strategy Override (Full-width Plan A / B / C + Large Full-Width Update Button) */}
            <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2.5 flex flex-col gap-2 min-h-0">
              <div className="flex items-center justify-between px-1 shrink-0">
                <span className="text-[11px] uppercase tracking-widest font-bold text-slate-400">
                  {tr('Strategie · Plan überschreiben', 'Strategy · Override Plan')}
                </span>
                {activePlanCode && (
                  <span className="text-xs font-mono text-cyan-300">Plan {activePlanCode}</span>
                )}
              </div>
              <div className="flex-[1.9] min-h-0 grid grid-cols-3 gap-2">
                {PLAN_CODES.map((code) => {
                  const info = planLookup[code]
                  const isActive = activePlanCode === code
                  const fp = flashProps(`plan-${code}`)
                  return (
                    <button
                      key={fp.key}
                      type="button"
                      disabled={!canEdit}
                      onClick={() => handleSelectPlan(code)}
                      style={fp.style}
                      className={`rounded-xl border-2 p-2.5 flex flex-col items-center justify-center text-center gap-1 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                        isActive
                          ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                      } ${fp.className}`}
                    >
                      <span
                        className={`text-[10px] uppercase font-bold ${
                          isActive ? 'text-cyan-300' : 'text-slate-400'
                        }`}
                      >
                        {isActive ? tr('● AKTIV', '● ACTIVE') : tr('Wählen', 'Select')}
                      </span>
                      <span className="text-2xl font-black leading-tight">PLAN {code}</span>
                      <span className="text-sm font-semibold text-slate-200 line-clamp-2 leading-snug max-w-full">
                        {info.title}
                      </span>
                      <span className="text-xs text-slate-300/80 line-clamp-1 max-w-full">{info.sub}</span>
                    </button>
                  )
                })}
              </div>
              <button
                key={stratRefreshFp.key}
                type="button"
                disabled={!canEdit || busyAction === 'strat-refresh'}
                onClick={handleRefreshStrategy}
                style={stratRefreshFp.style}
                className={`flex-[0.65] min-h-0 w-full rounded-xl bg-carbon-800 border-2 border-carbon-600 hover:border-cyan-400/70 active:scale-[0.98] inline-flex items-center justify-center gap-2 text-sm font-extrabold tracking-wide text-cyan-300 transition disabled:opacity-50 ${stratRefreshFp.className}`}
              >
                <RefreshCw className={`w-4 h-4 shrink-0 ${busyAction === 'strat-refresh' ? 'animate-spin' : ''}`} />
                <span>{tr('STRATEGIE AKTUALISIEREN', 'UPDATE STRATEGY')}</span>
              </button>
            </div>

            {/* Tier 4 (Tablet Portrait): 3x2 Square Motorsport Tyre Tiles */}
            {showTyres && (
              <div className="min-h-0">
                <TyreCompoundSelector
                  value={currentTyre}
                  onChange={(next) => {
                    if (canEdit) void handleSelectTyre(next)
                  }}
                  allowedCompounds={allowedTyres}
                  gridClassName="grid-cols-3 grid-rows-2"
                  size="tile"
                  ackFlash={tyreFlash}
                />
              </div>
            )}
          </div>
        ) : !showTyres ? (
          /* SMARTPHONE PORTRAIT (NO TYRES): 3-Row Full-Width Direct Selection (Pit+Radio / Weather 2x2 / Plan A-B-C + Update) */
          <div className="flex-1 min-h-0 grid grid-rows-[0.78fr_1.06fr_1.16fr] gap-2.5 overflow-hidden">
            {/* Row 1: PIT CONFIRM + FUNK MUTE */}
            <div className="min-h-0 grid grid-cols-2 gap-2.5">
              <button
                key={pitFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handlePitConfirm}
                style={pitFp.style}
                className={`rounded-2xl border-2 p-2.5 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  pitConfirmed
                    ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                    : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                } ${pitFp.className}`}
              >
                <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-slate-400">
                  <Flag className="w-3 h-3" />
                  {tr('Boxenstopp', 'Pit Stop')}
                </span>
                <span className="text-xl font-black tracking-tight leading-tight">
                  {pitConfirmed ? tr('BOX BESTÄTIGT', 'PIT CONFIRMED') : 'PIT CONFIRM'}
                </span>
                <span className="text-[10px] text-slate-400 leading-tight">
                  {pitConfirmed ? tr('Tippen: Abbrechen', 'Tap to cancel') : tr('Tippen: Anmelden', 'Tap to confirm')}
                </span>
              </button>

              <button
                key={muteFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handleToggleMute}
                style={muteFp.style}
                className={`rounded-2xl border-2 p-2.5 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  effectiveRadioOn
                    ? 'bg-carbon-800 border-carbon-600 text-emerald-300 hover:border-cyan-400/70'
                    : 'bg-amber-500/20 border-amber-400 text-amber-200'
                } ${muteFp.className}`}
              >
                <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-slate-400">
                  {effectiveRadioOn ? <Volume2 className="w-3 h-3" /> : <VolumeX className="w-3 h-3" />}
                  {tr('Boxenfunk', 'Pit Radio')}
                </span>
                <span className="text-xl font-black tracking-tight leading-tight">
                  {effectiveRadioOn ? tr('FUNK EIN', 'RADIO ON') : tr('STUMM', 'MUTED')}
                </span>
                <span className="text-[10px] text-slate-400 leading-tight">
                  {effectiveRadioOn ? tr('Tippen: Stumm', 'Tap to mute') : tr('Tippen: EIN', 'Tap to unmute')}
                </span>
              </button>
            </div>

            {/* Row 2: Direct Weather 2x2 (Full Width) */}
            <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2.5 flex flex-col gap-2 min-h-0">
              <div className="flex items-center justify-between px-1 shrink-0">
                <span className="text-[10px] uppercase tracking-widest font-bold text-slate-400">
                  {tr('Wetter · Direktanwahl', 'Weather · Direct Select')}
                </span>
                <span className="text-[11px] font-mono text-cyan-300">{activeWeatherOpt.label}</span>
              </div>
              <div className="flex-1 min-h-0 grid grid-cols-2 grid-rows-2 gap-2">
                {weatherOptions.map((w) => {
                  const Icon = w.icon
                  const isActive = currentWeather === w.code
                  const fp = flashProps(`weather-${w.code}`)
                  return (
                    <button
                      key={fp.key}
                      type="button"
                      disabled={!canEdit}
                      onClick={() => handleSelectWeather(w.code)}
                      style={fp.style}
                      className={`rounded-xl border-2 px-2 py-1.5 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                        isActive
                          ? w.activeCls
                          : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                      } ${fp.className}`}
                    >
                      <Icon className="w-4 h-4 shrink-0 opacity-85" />
                      <span className="text-base font-black tracking-tight leading-tight">{w.label}</span>
                      <span className="text-[10px] text-slate-400 leading-tight">{w.sub}</span>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Row 3: Direct Strategy Plan Override (Full Width Plan A/B/C + Large Update Button) */}
            <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2.5 flex flex-col gap-2 min-h-0">
              <div className="flex items-center justify-between px-1 shrink-0">
                <span className="text-[10px] uppercase tracking-widest font-bold text-slate-400">
                  {tr('Strategie · Plan überschreiben', 'Strategy · Override Plan')}
                </span>
                {activePlanCode && (
                  <span className="text-[11px] font-mono text-cyan-300">Plan {activePlanCode}</span>
                )}
              </div>
              <div className="flex-[1.6] min-h-0 grid grid-cols-3 gap-2">
                {PLAN_CODES.map((code) => {
                  const info = planLookup[code]
                  const isActive = activePlanCode === code
                  const fp = flashProps(`plan-${code}`)
                  return (
                    <button
                      key={fp.key}
                      type="button"
                      disabled={!canEdit}
                      onClick={() => handleSelectPlan(code)}
                      style={fp.style}
                      className={`rounded-xl border-2 p-2 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                        isActive
                          ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                      } ${fp.className}`}
                    >
                      <span
                        className={`text-[9px] uppercase font-bold ${
                          isActive ? 'text-cyan-300' : 'text-slate-400'
                        }`}
                      >
                        {isActive ? tr('● AKTIV', '● ACTIVE') : tr('Wählen', 'Select')}
                      </span>
                      <span className="text-xl font-black leading-tight">PLAN {code}</span>
                      <span className="text-[11px] font-semibold text-slate-300 line-clamp-2 leading-tight max-w-full">
                        {info.title}
                      </span>
                    </button>
                  )
                })}
              </div>
              <button
                key={stratRefreshFp.key}
                type="button"
                disabled={!canEdit || busyAction === 'strat-refresh'}
                onClick={handleRefreshStrategy}
                style={stratRefreshFp.style}
                className={`flex-[0.85] min-h-0 w-full rounded-xl bg-carbon-800 border-2 border-carbon-600 hover:border-cyan-400/70 active:scale-[0.98] inline-flex items-center justify-center gap-2 text-sm font-extrabold tracking-wide text-cyan-300 transition disabled:opacity-50 ${stratRefreshFp.className}`}
              >
                <RefreshCw className={`w-4 h-4 shrink-0 ${busyAction === 'strat-refresh' ? 'animate-spin' : ''}`} />
                <span>{tr('STRATEGIE AKTUALISIEREN', 'UPDATE STRATEGY')}</span>
              </button>
            </div>
          </div>
        ) : (
          /* SMARTPHONE LAYOUT (WITH TYRES): 2x2 main buttons + side-by-side (Landscape) or stacked (Portrait) 3x2 big tyre tiles */
          <div
            className={`flex-1 min-h-0 flex gap-2.5 overflow-hidden ${
              isLandscape ? 'flex-row' : 'flex-col'
            }`}
          >
            <div
              className={`${
                showTyres ? (isLandscape ? 'flex-[1.25]' : 'flex-[1.12]') : 'flex-1'
              } min-h-0 min-w-0 grid grid-cols-2 grid-rows-2 gap-2.5 overflow-hidden`}
            >
              {/* 1. PIT CONFIRM */}
              <button
                key={pitFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handlePitConfirm}
                style={pitFp.style}
                className={`rounded-2xl border-2 p-2 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  pitConfirmed
                    ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                    : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                } ${pitFp.className}`}
              >
                <span className="text-[10px] uppercase tracking-wider font-bold text-slate-400">
                  {tr('Boxenstopp', 'Pit Stop')}
                </span>
                <span className="text-xl sm:text-2xl font-black tracking-tight leading-tight">
                  {pitConfirmed ? tr('BOX BESTÄTIGT', 'PIT CONFIRMED') : 'PIT CONFIRM'}
                </span>
                <span className="text-[10px] text-slate-400 leading-tight">
                  {pitConfirmed ? tr('Tippen: Abbrechen', 'Tap to cancel') : tr('Tippen: Anmelden', 'Tap to confirm')}
                </span>
              </button>

              {/* 2. WEATHER CYCLE */}
              <button
                key={weatherCycleFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handleCycleWeather}
                style={weatherCycleFp.style}
                className={`rounded-2xl border-2 p-2 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  currentWeather === 'auto'
                    ? 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                    : activeWeatherOpt.activeCls
                } ${weatherCycleFp.className}`}
              >
                <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-slate-400">
                  <ActiveWeatherIcon className="w-3 h-3" />
                  {tr('Wetter', 'Weather')}
                </span>
                <span className="text-xl sm:text-2xl font-black tracking-tight leading-tight">
                  {activeWeatherOpt.label}
                </span>
                <span className="text-[10px] text-slate-400 leading-tight">{activeWeatherOpt.sub}</span>
              </button>

              {/* 3. RADIO MUTE */}
              <button
                key={muteFp.key}
                type="button"
                disabled={!canEdit}
                onClick={handleToggleMute}
                style={muteFp.style}
                className={`rounded-2xl border-2 p-2 flex flex-col items-center justify-center text-center gap-0.5 transition active:scale-[0.98] disabled:opacity-50 min-h-0 overflow-hidden ${
                  effectiveRadioOn
                    ? 'bg-carbon-800 border-carbon-600 text-emerald-300 hover:border-cyan-400/70'
                    : 'bg-amber-500/20 border-amber-400 text-amber-200'
                } ${muteFp.className}`}
              >
                <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-slate-400">
                  {effectiveRadioOn ? <Volume2 className="w-3 h-3" /> : <VolumeX className="w-3 h-3" />}
                  {tr('Boxenfunk', 'Pit Radio')}
                </span>
                <span className="text-xl sm:text-2xl font-black tracking-tight leading-tight">
                  {effectiveRadioOn ? tr('FUNK EIN', 'RADIO ON') : tr('STUMM', 'MUTED')}
                </span>
                <span className="text-[10px] text-slate-400 leading-tight">
                  {effectiveRadioOn ? tr('Tippen: Stumm', 'Tap to mute') : tr('Tippen: EIN', 'Tap to unmute')}
                </span>
              </button>

              {/* 4. STRATEGY OVERRIDE (PLAN A / B / C + Large Full-Width Update Button) */}
              <div className="bg-carbon-900 border border-carbon-800 rounded-2xl p-2 flex flex-col gap-1.5 min-h-0 overflow-hidden">
                <div className="flex-[1.55] min-h-0 grid grid-cols-3 gap-1.5">
                  {PLAN_CODES.map((code) => {
                    const isActive = activePlanCode === code
                    const fp = flashProps(`plan-${code}`)
                    return (
                      <button
                        key={fp.key}
                        type="button"
                        disabled={!canEdit}
                        onClick={() => handleSelectPlan(code)}
                        style={fp.style}
                        className={`rounded-xl border-2 p-1 flex flex-col items-center justify-center text-center transition active:scale-[0.97] disabled:opacity-50 min-h-0 overflow-hidden ${
                          isActive
                            ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        } ${fp.className}`}
                      >
                        <span className="text-[9px] uppercase font-bold text-slate-400 leading-none">
                          Plan
                        </span>
                        <span className="text-xl font-black leading-tight mt-0.5">{code}</span>
                      </button>
                    )
                  })}
                </div>
                <button
                  key={stratRefreshFp.key}
                  type="button"
                  disabled={!canEdit || busyAction === 'strat-refresh'}
                  onClick={handleRefreshStrategy}
                  style={stratRefreshFp.style}
                  className={`flex-1 min-h-0 w-full rounded-xl bg-carbon-800 border-2 border-carbon-600 hover:border-cyan-400/70 active:scale-[0.98] inline-flex items-center justify-center gap-1.5 text-xs font-extrabold tracking-wide text-cyan-300 transition disabled:opacity-50 ${stratRefreshFp.className}`}
                >
                  <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${busyAction === 'strat-refresh' ? 'animate-spin' : ''}`} />
                  <span>{tr('UPDATE', 'UPDATE')}</span>
                </button>
              </div>
            </div>

            {/* Big proportional 3x2 Motorsport Tyre Block (below on Portrait, right side on Landscape) */}
            {showTyres && (
              <div className={`${isLandscape ? 'flex-[1]' : 'flex-[0.98]'} min-h-0 min-w-0`}>
                <TyreCompoundSelector
                  value={currentTyre}
                  onChange={(next) => {
                    if (canEdit) void handleSelectTyre(next)
                  }}
                  allowedCompounds={allowedTyres}
                  gridClassName="grid-cols-3 grid-rows-2"
                  size="tile"
                  ackFlash={tyreFlash}
                />
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
