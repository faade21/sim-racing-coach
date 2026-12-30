import React, { useEffect, useState } from 'react'
import { CheckCircle2, Flag, Fuel, Gamepad2, Play, Radio, Timer, Wrench, X } from 'lucide-react'
import { useI18n } from '../i18n'
import type { RaceConfig } from '../types'

type SimId = 'GranTurismo7' | 'AssettoCorsaCompetizione' | 'IRacing' | 'LeMansUltimate'

interface Props {
  open: boolean
  activeGame: string
  config: RaceConfig
  simhubConnected: boolean
  radioEnabled: boolean
  onConfirm: (selectedGame: SimId, patch: Partial<RaceConfig>) => Promise<void>
  onDismiss: () => void
}

const SIM_OPTIONS: Array<{
  id: SimId
  short: string
  name: string
  hintDe: string
  hintEn: string
}> = [
  {
    id: 'GranTurismo7',
    short: 'GT7',
    name: 'Gran Turismo 7',
    hintDe: 'Renndauer & Startreifen manuell',
    hintEn: 'Manual race length & start tyre',
  },
  {
    id: 'AssettoCorsaCompetizione',
    short: 'ACC',
    name: 'Assetto Corsa Comp.',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
  {
    id: 'IRacing',
    short: 'iRacing',
    name: 'iRacing',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
  {
    id: 'LeMansUltimate',
    short: 'LMU',
    name: 'Le Mans Ultimate',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
]

function normalizeSimId(raw: string): SimId {
  const s = (raw || '').toLowerCase()
  if (s.includes('competizione') || s === 'acc') return 'AssettoCorsaCompetizione'
  if (s.includes('iracing')) return 'IRacing'
  if (s.includes('lemans') || s.includes('le mans') || s === 'lmu') return 'LeMansUltimate'
  return 'GranTurismo7'
}

export const RacePreflightModal: React.FC<Props> = ({
  open,
  activeGame,
  config,
  simhubConnected,
  radioEnabled,
  onConfirm,
  onDismiss,
}) => {
  const { tr } = useI18n()
  const [selectedSim, setSelectedSim] = useState<SimId>(() => normalizeSimId(activeGame))
  const [distMode, setDistMode] = useState<'auto' | 'time_min' | 'laps'>(config.distance_override_mode || 'auto')
  const [distValue, setDistValue] = useState<number>(config.distance_override_value || 0)
  const [startTyre, setStartTyre] = useState<NonNullable<RaceConfig['tyre_compound_override']>>(
    config.tyre_compound_override || 'auto'
  )
  const [mandatoryStops, setMandatoryStops] = useState<number>(config.mandatory_pit_stops || 0)
  const [mandatoryTyreChange, setMandatoryTyreChange] = useState<boolean>(Boolean(config.mandatory_tyre_change))
  const [pitLoss, setPitLoss] = useState<number>(config.pit_stop_loss_s ?? 30)
  const [safetyMargin, setSafetyMargin] = useState<number>(config.safety_margin_laps ?? 1.0)
  const [saving, setSaving] = useState(false)

  // Re-sync local form values whenever the overlay opens
  useEffect(() => {
    if (!open) return
    const sim = normalizeSimId(activeGame)
    setSelectedSim(sim)
    const initialMode = config.distance_override_mode || 'auto'
    if (sim === 'GranTurismo7' && initialMode === 'auto') {
      setDistMode('time_min')
      setDistValue(config.distance_override_value > 0 ? config.distance_override_value : 60)
    } else {
      setDistMode(initialMode)
      setDistValue(config.distance_override_value || 0)
    }
    setStartTyre(config.tyre_compound_override || 'auto')
    setMandatoryStops(config.mandatory_pit_stops || 0)
    setMandatoryTyreChange(Boolean(config.mandatory_tyre_change))
    setPitLoss(config.pit_stop_loss_s ?? 30)
    setSafetyMargin(config.safety_margin_laps ?? 1.0)
  }, [open, activeGame, config])

  if (!open) return null

  const isGt7 = selectedSim === 'GranTurismo7'

  const handleSelectSim = (sim: SimId) => {
    setSelectedSim(sim)
    if (sim === 'GranTurismo7') {
      if (distMode === 'auto') {
        setDistMode('time_min')
        setDistValue(distValue > 0 ? distValue : 60)
      }
    } else {
      setDistMode('auto')
      setStartTyre('auto')
    }
  }

  const handleSubmit = async () => {
    if (saving) return
    setSaving(true)
    try {
      await onConfirm(selectedSim, {
        mode: 'race',
        distance_override_mode: distMode,
        distance_override_value: distMode === 'auto' ? 0 : Math.max(1, distValue || 1),
        tyre_compound_override: isGt7 ? startTyre : 'auto',
        mandatory_pit_stops: mandatoryStops,
        mandatory_tyre_change: mandatoryTyreChange,
        pit_stop_loss_s: Math.max(5, Math.min(120, pitLoss || 30)),
        safety_margin_laps: Math.max(0.2, Math.min(5, safetyMargin || 1.0)),
      })
    } finally {
      setSaving(false)
    }
  }

  const tyreButtons: Array<{
    key: NonNullable<RaceConfig['tyre_compound_override']>
    code: string
    label: string
    activeCls: string
    idleAccent: string
  }> = [
    {
      key: 'hard',
      code: 'RH',
      label: 'Hard',
      activeCls: 'bg-slate-100 text-carbon-950 border-white shadow-lg shadow-white/20 ring-2 ring-white/40 tyre-hard-active',
      idleAccent: 'border-l-4 border-l-slate-200',
    },
    {
      key: 'medium',
      code: 'RM',
      label: 'Medium',
      activeCls: 'bg-amber-400 text-carbon-950 border-amber-300 shadow-lg shadow-amber-500/25 ring-2 ring-amber-300/40',
      idleAccent: 'border-l-4 border-l-amber-400',
    },
    {
      key: 'soft',
      code: 'RS',
      label: 'Soft',
      activeCls: 'bg-rose-500 text-white border-rose-400 shadow-lg shadow-rose-500/25 ring-2 ring-rose-400/40',
      idleAccent: 'border-l-4 border-l-rose-500',
    },
    {
      key: 'inter',
      code: 'IM',
      label: 'Inter',
      activeCls: 'bg-emerald-500 text-carbon-950 border-emerald-400 shadow-lg shadow-emerald-500/25 ring-2 ring-emerald-400/40',
      idleAccent: 'border-l-4 border-l-emerald-500',
    },
    {
      key: 'wet',
      code: 'W',
      label: 'Wet',
      activeCls: 'bg-sky-500 text-carbon-950 border-sky-400 shadow-lg shadow-sky-500/25 ring-2 ring-sky-400/40',
      idleAccent: 'border-l-4 border-l-sky-500',
    },
    {
      key: 'auto',
      code: 'AUTO',
      label: tr('Automatik', 'Auto'),
      activeCls: 'bg-cyan-500 text-carbon-950 border-cyan-400 shadow-lg shadow-cyan-500/25 ring-2 ring-cyan-400/40',
      idleAccent: 'border-l-4 border-l-cyan-500/70',
    },
  ]

  return (
    <div className="fixed inset-0 z-50 bg-carbon-950/80 backdrop-blur-sm flex items-center justify-center p-2.5 sm:p-4">
      <div className="w-full max-w-2xl max-h-[92dvh] flex flex-col bg-carbon-900 border border-carbon-600 rounded-2xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-4 sm:px-5 py-3.5 border-b border-carbon-700 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center shrink-0">
              <Flag className="w-5 h-5 text-cyan-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm sm:text-base font-extrabold text-slate-100 truncate">
                {tr('Pre-Race Preflight Check', 'Pre-Race Preflight Check')}
              </h2>
              <p className="text-[11px] text-slate-400 truncate">
                {tr(
                  'Spiel & Rennparameter kurz prüfen — danach startet die Live-Pitwall.',
                  'Quickly confirm simulator & race rules — then launch the live Pitwall.'
                )}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onDismiss}
            title={tr('Schließen', 'Close')}
            className="p-2 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-400 hover:text-slate-100 hover:border-cyan-400/70 transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Scrollable body (decoupled from grid for iOS Safari) */}
        <div className="flex-1 min-h-0 overflow-y-auto p-4 sm:p-5 space-y-4">
          {/* Step 1: Simulator */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <Gamepad2 className="w-3.5 h-3.5 text-cyan-400" />
                {tr('1. Simulator wählen', '1. Select Simulator')}
              </span>
              <div className="flex items-center gap-2 text-[10px]">
                <span
                  className={`px-2 py-0.5 rounded border font-semibold ${
                    simhubConnected
                      ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                      : 'bg-carbon-950 border-carbon-800 text-slate-400'
                  }`}
                >
                  {simhubConnected ? tr('Telemetrie aktiv', 'Telemetry live') : tr('Standby', 'Standby')}
                </span>
                <span
                  className={`px-2 py-0.5 rounded border font-semibold inline-flex items-center gap-1 ${
                    radioEnabled
                      ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                      : 'bg-amber-500/15 border-amber-500/40 text-amber-300'
                  }`}
                >
                  <Radio className="w-3 h-3" />
                  {radioEnabled ? tr('Funk EIN', 'Radio ON') : tr('Funk AUS', 'Radio OFF')}
                </span>
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {SIM_OPTIONS.map((sim) => {
                const active = selectedSim === sim.id
                return (
                  <button
                    key={sim.id}
                    type="button"
                    onClick={() => handleSelectSim(sim.id)}
                    className={`text-left px-3 py-2.5 rounded-xl border transition ${
                      active
                        ? 'bg-cyan-500/15 border-cyan-500 text-cyan-200 ring-1 ring-cyan-500/40'
                        : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                    }`}
                  >
                    <div className="text-sm font-black tracking-tight">{sim.short}</div>
                    <div className="text-[10px] text-slate-400 leading-tight mt-0.5">
                      {tr(sim.hintDe, sim.hintEn)}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Step 2: Race Format / Distance */}
          <div className="bg-carbon-950 border border-carbon-800 rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <Timer className="w-3.5 h-3.5 text-cyan-400" />
                {tr('2. Renndistanz / Format', '2. Race Distance / Format')}
              </span>
              <div className="inline-flex rounded-lg bg-carbon-900 border border-carbon-700 p-0.5 text-[11px]">
                {!isGt7 && (
                  <button
                    type="button"
                    onClick={() => setDistMode('auto')}
                    className={`px-2.5 py-1 rounded-md font-bold transition ${
                      distMode === 'auto' ? 'bg-cyan-500 text-carbon-950' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    {tr('Auto (Sim)', 'Auto (Sim)')}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setDistMode('time_min')
                    if (!distValue || distValue <= 0) setDistValue(60)
                  }}
                  className={`px-2.5 py-1 rounded-md font-bold transition ${
                    distMode === 'time_min' ? 'bg-cyan-500 text-carbon-950' : 'text-slate-300 hover:text-white'
                  }`}
                >
                  {tr('Zeit (Min)', 'Time (min)')}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setDistMode('laps')
                    if (!distValue || distValue <= 0) setDistValue(10)
                  }}
                  className={`px-2.5 py-1 rounded-md font-bold transition ${
                    distMode === 'laps' ? 'bg-cyan-500 text-carbon-950' : 'text-slate-300 hover:text-white'
                  }`}
                >
                  {tr('Runden', 'Laps')}
                </button>
                {isGt7 && (
                  <button
                    type="button"
                    onClick={() => setDistMode('auto')}
                    className={`px-2.5 py-1 rounded-md font-bold transition ${
                      distMode === 'auto' ? 'bg-cyan-500 text-carbon-950' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    {tr('Offen', 'Auto')}
                  </button>
                )}
              </div>
            </div>

            {distMode === 'time_min' && (
              <div className="flex flex-wrap items-center gap-1.5">
                {[15, 30, 45, 60, 90].map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setDistValue(m)}
                    className={`px-3 py-2 rounded-lg text-xs font-extrabold border transition ${
                      distValue === m
                        ? 'bg-cyan-500 text-carbon-950 border-cyan-400'
                        : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                    }`}
                  >
                    {m} min
                  </button>
                ))}
                <div className="flex items-center gap-1.5 ml-auto">
                  <input
                    type="number"
                    min={1}
                    max={1440}
                    value={distValue || ''}
                    onChange={(e) => setDistValue(Math.max(1, Number(e.target.value) || 0))}
                    className="w-20 px-2.5 py-2 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 text-center"
                  />
                  <span className="text-[11px] text-slate-400">min</span>
                </div>
              </div>
            )}

            {distMode === 'laps' && (
              <div className="flex flex-wrap items-center gap-1.5">
                {[5, 7, 10, 15, 20, 30].map((l) => (
                  <button
                    key={l}
                    type="button"
                    onClick={() => setDistValue(l)}
                    className={`px-3 py-2 rounded-lg text-xs font-extrabold border transition ${
                      distValue === l
                        ? 'bg-cyan-500 text-carbon-950 border-cyan-400'
                        : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                    }`}
                  >
                    {l} {tr('R', 'L')}
                  </button>
                ))}
                <div className="flex items-center gap-1.5 ml-auto">
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={distValue || ''}
                    onChange={(e) => setDistValue(Math.max(1, Number(e.target.value) || 0))}
                    className="w-20 px-2.5 py-2 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 text-center"
                  />
                  <span className="text-[11px] text-slate-400">{tr('Runden', 'Laps')}</span>
                </div>
              </div>
            )}

            {distMode === 'auto' && (
              <p className="text-[11px] text-slate-400">
                {isGt7
                  ? tr(
                      'Hinweis: GT7 sendet bei Zeitrennen keine Restzeit über UDP — wähle oben idealerweise Zeit (Min) oder Runden für exakte Sprit- & Boxenstrategie.',
                      'Note: GT7 does not send remaining time for timed races over UDP — select Time (min) or Laps above for accurate fuel & pit strategy.'
                    )
                  : tr(
                      'Restzeit & Runden werden automatisch live vom Simulator übernommen.',
                      'Remaining time and laps are read automatically from the simulator.'
                    )}
              </p>
            )}
          </div>

          {/* Step 3: Start Tyre (GT7) */}
          {isGt7 && (
            <div className="space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <Wrench className="w-3.5 h-3.5 text-cyan-400" />
                {tr('3. Startreifen (GT7)', '3. Starting Tyre (GT7)')}
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {tyreButtons.map((btn) => {
                  const active = startTyre === btn.key
                  return (
                    <button
                      key={btn.key}
                      type="button"
                      onClick={() => setStartTyre(btn.key)}
                      className={`min-h-[52px] px-3 py-2 rounded-xl border flex items-center justify-between transition ${
                        active
                          ? btn.activeCls
                          : `bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70 ${btn.idleAccent}`
                      }`}
                    >
                      <span className="text-base font-black tracking-tight">{btn.code}</span>
                      <span className={`text-xs font-bold ${active ? 'opacity-90' : 'text-slate-300'}`}>
                        {btn.label}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {/* Step 4: Pit Rules & Fuel Reserve */}
          <div className="bg-carbon-950 border border-carbon-800 rounded-xl p-3.5 space-y-3">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <Fuel className="w-3.5 h-3.5 text-cyan-400" />
              {isGt7
                ? tr('4. Boxenstopp-Regeln & Sprit-Reserve', '4. Pit Rules & Fuel Margin')
                : tr('3. Boxenstopp-Regeln & Sprit-Reserve', '3. Pit Rules & Fuel Margin')}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Pflichtstopps', 'Mandatory Stops')}
                </div>
                <div className="flex gap-1.5">
                  {[0, 1, 2].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setMandatoryStops(n)}
                      className={`flex-1 py-2 rounded-lg text-xs font-extrabold border transition ${
                        mandatoryStops === n
                          ? 'bg-cyan-500 text-carbon-950 border-cyan-400'
                          : 'bg-carbon-800 border-carbon-600 text-slate-100 hover:border-cyan-400/70'
                      }`}
                    >
                      {n}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Boxenverlust (Sek.)', 'Pit Stop Loss (s)')}
                </div>
                <input
                  type="number"
                  min={5}
                  max={120}
                  value={pitLoss}
                  onChange={(e) => setPitLoss(Number(e.target.value) || 30)}
                  className="w-full px-3 py-2 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100"
                />
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Sprit-Reserve (Runden)', 'Fuel Margin (laps)')}
                </div>
                <input
                  type="number"
                  step={0.2}
                  min={0.2}
                  max={5}
                  value={safetyMargin}
                  onChange={(e) => setSafetyMargin(Number(e.target.value) || 1.0)}
                  className="w-full px-3 py-2 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100"
                />
              </div>
            </div>
            {mandatoryStops > 0 && (
              <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer select-none pt-1">
                <input
                  type="checkbox"
                  checked={mandatoryTyreChange}
                  onChange={(e) => setMandatoryTyreChange(e.target.checked)}
                  className="rounded border-carbon-600 bg-carbon-900 text-cyan-500"
                />
                <span>{tr('Pflicht-Reifenwechsel beim Boxenstopp', 'Mandatory tyre change at pit stop')}</span>
              </label>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-4 sm:px-5 py-3.5 border-t border-carbon-700 bg-carbon-900/95 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
          <button
            type="button"
            onClick={onDismiss}
            className="px-3.5 py-2.5 rounded-xl text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 transition"
          >
            {tr('Überspringen', 'Skip')}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSubmit}
            className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-sm font-bold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 transition shadow-lg shadow-cyan-500/20 disabled:opacity-60"
          >
            {saving ? <CheckCircle2 className="w-4 h-4 animate-pulse" /> : <Play className="w-4 h-4 fill-current" />}
            <span>{tr('Rennen fahren', 'Start Race Pitwall')}</span>
          </button>
        </div>
      </div>
    </div>
  )
}
