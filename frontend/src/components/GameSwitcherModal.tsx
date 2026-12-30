import React, { useState } from 'react'
import { AlertTriangle, CheckCircle2, Gamepad2, Loader2, X } from 'lucide-react'
import { api } from '../api'
import { useI18n } from '../i18n'
import type { LiveStatus } from '../types'

interface SimulatorOption {
  id: string
  short: string
  name: string
  subtitle: string
  gradient: string
  accentText: string
  accentBorder: string
}

const SIMULATORS: SimulatorOption[] = [
  {
    id: 'AssettoCorsaCompetizione',
    short: 'ACC',
    name: 'Assetto Corsa Competizione',
    subtitle: 'GT3 / GT4 • Official GT World Challenge',
    gradient: 'from-rose-950/90 via-carbon-900 to-carbon-950',
    accentText: 'text-rose-300',
    accentBorder: 'border-rose-500/40',
  },
  {
    id: 'IRacing',
    short: 'iRacing',
    name: 'iRacing',
    subtitle: 'Online Sim Racing • Multi-Class & Endurance',
    gradient: 'from-sky-950/90 via-carbon-900 to-carbon-950',
    accentText: 'text-sky-300',
    accentBorder: 'border-sky-500/40',
  },
  {
    id: 'LMU',
    short: 'LMU',
    name: 'Le Mans Ultimate',
    subtitle: 'FIA WEC • Hypercar, LMP2 & LMGT3',
    gradient: 'from-amber-950/90 via-carbon-900 to-carbon-950',
    accentText: 'text-amber-300',
    accentBorder: 'border-amber-500/40',
  },
  {
    id: 'GranTurismo7',
    short: 'GT7',
    name: 'Gran Turismo 7',
    subtitle: 'PlayStation UDP • Daily Races & Endurance',
    gradient: 'from-cyan-950/90 via-carbon-900 to-carbon-950',
    accentText: 'text-cyan-300',
    accentBorder: 'border-cyan-500/40',
  },
]

function normalizeGameKey(raw: string): string {
  const clean = (raw || '').toLowerCase().replace(/[^a-z0-9]/g, '')
  if (clean === 'acc' || clean.includes('competizione')) return 'assettocorsacompetizione'
  if (clean === 'iracing') return 'iracing'
  if (clean === 'lmu' || clean.includes('lemans')) return 'lmu'
  if (clean === 'gt7' || clean.includes('granturismo7')) return 'granturismo7'
  return clean
}

interface Props {
  live: LiveStatus | null
  currentFilterGame: string
  onClose: () => void
  onSwitched: (gameId: string, message: string, ok: boolean) => void
}

export const GameSwitcherModal: React.FC<Props> = ({
  live,
  currentFilterGame,
  onClose,
  onSwitched,
}) => {
  const { tr } = useI18n()
  const [switchingId, setSwitchingId] = useState<string | null>(null)
  const [confirmDrivingGame, setConfirmDrivingGame] = useState<SimulatorOption | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const activeSimHubRaw =
    live?.simhub_connected && live?.game ? live.game : live?.simhub_active_game || ''
  const activeSimHubNorm = normalizeGameKey(activeSimHubRaw)
  const activeFilterNorm = normalizeGameKey(currentFilterGame)
  const isDriving = Boolean(live?.simhub_connected && (live?.speed_kmh ?? 0) > 15)

  const performSwitch = async (sim: SimulatorOption, force = false) => {
    setSwitchingId(sim.id)
    setErrorMsg(null)
    try {
      const res = await api.switchSimHubGame(sim.id, force)
      setConfirmDrivingGame(null)
      onSwitched(sim.id, res.message, true)
      onClose()
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err)
      setErrorMsg(tr(`SimHub-Wechsel fehlgeschlagen: ${msg}`, `SimHub game switch failed: ${msg}`))
      // Still allow user to see error cleanly without losing the modal
    } finally {
      setSwitchingId(null)
    }
  }

  const handleTileClick = (sim: SimulatorOption) => {
    if (switchingId) return
    setErrorMsg(null)
    if (isDriving && normalizeGameKey(sim.id) !== activeSimHubNorm) {
      setConfirmDrivingGame(sim)
      return
    }
    void performSwitch(sim, false)
  }

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full sm:max-w-3xl bg-carbon-900 border border-carbon-600 rounded-t-2xl sm:rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[92dvh]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 sm:px-5 py-3.5 border-b border-carbon-700 bg-carbon-950/70 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center shrink-0">
              <Gamepad2 className="w-5 h-5 text-cyan-300" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm sm:text-base font-bold text-slate-100 truncate">
                {tr('Simulator in SimHub wechseln', 'Switch Simulator in SimHub')}
              </h2>
              <p className="text-[11px] sm:text-xs text-slate-400">
                {tr(
                  'Schaltet das aktive Spiel in SimHub um und setzt die Vorauswahl im Session-Picker.',
                  'Switches the active game in SimHub and updates the session picker filter.'
                )}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-lg bg-carbon-800 text-slate-400 hover:text-slate-100 transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Driving Safety Confirmation Banner (only when speed > 15 km/h) */}
        {confirmDrivingGame && (
          <div className="mx-4 sm:mx-5 mt-3.5 p-3 rounded-xl bg-amber-500/15 border border-amber-400/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start gap-2.5 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <strong className="block">
                  {tr(
                    `Dein Fahrzeug bewegt sich gerade (${(live?.speed_kmh ?? 0).toFixed(0)} km/h)!`,
                    `Your car is currently moving (${(live?.speed_kmh ?? 0).toFixed(0)} km/h)!`
                  )}
                </strong>
                <span>
                  {tr(
                    `Wirklich jetzt in SimHub auf ${confirmDrivingGame.name} umschalten? Die laufende Telemetrie-Aufzeichnung wird dadurch getrennt.`,
                    `Switch SimHub to ${confirmDrivingGame.name} right now? This will interrupt the active telemetry recording.`
                  )}
                </span>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setConfirmDrivingGame(null)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-200 hover:text-white"
              >
                {tr('Abbrechen', 'Cancel')}
              </button>
              <button
                type="button"
                disabled={switchingId !== null}
                onClick={() => performSwitch(confirmDrivingGame, true)}
                className="px-3 py-1.5 rounded-lg text-xs font-bold bg-amber-400 text-carbon-950 hover:bg-amber-300 disabled:opacity-50"
              >
                {tr('Trotzdem wechseln', 'Switch anyway')}
              </button>
            </div>
          </div>
        )}

        {/* Error Feedback */}
        {errorMsg && (
          <div className="mx-4 sm:mx-5 mt-3.5 p-3 rounded-xl bg-rose-500/15 border border-rose-500/50 text-xs text-rose-200">
            {errorMsg}
          </div>
        )}

        {/* Large 2x2 Simulator Banner Tiles — scroll container strictly separated from CSS grid for iOS Safari */}
        <div className="flex-1 min-h-0 overflow-y-auto p-3.5 sm:p-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
            {SIMULATORS.map((sim) => {
              const normId = normalizeGameKey(sim.id)
              const isSimHubActive = Boolean(activeSimHubNorm && activeSimHubNorm === normId)
              const isFilterSelected = Boolean(activeFilterNorm && activeFilterNorm === normId)
              const isBusy = switchingId === sim.id

              return (
                <button
                  key={sim.id}
                  type="button"
                  disabled={switchingId !== null}
                  onClick={() => handleTileClick(sim)}
                  className={`group shrink-0 rounded-2xl overflow-hidden text-left border-2 transition-all duration-150 focus:outline-none disabled:opacity-60 flex flex-col bg-carbon-950 shadow-lg ${
                    isSimHubActive
                      ? 'border-emerald-400 shadow-emerald-500/15 ring-1 ring-emerald-400/40'
                      : 'border-carbon-700 hover:border-cyan-400/80 hover:scale-[1.01]'
                  }`}
                >
                  {/* Zone 1: Custom Motorsport Vector Artwork (100% self-contained across Windows & Docker) */}
                  <div
                    className={`relative w-full h-20 sm:h-28 overflow-hidden bg-gradient-to-br ${sim.gradient} shrink-0 flex items-center justify-center`}
                    style={{ backgroundColor: '#0b0f17' }}
                  >
                    {/* Subtle bespoke motorsport SVG backdrop per simulator */}
                    {sim.id === 'AssettoCorsaCompetizione' && (
                      <svg
                        viewBox="0 0 320 120"
                        preserveAspectRatio="none"
                        className="absolute inset-0 w-full h-full opacity-45 pointer-events-none"
                        aria-hidden="true"
                      >
                        <defs>
                          <linearGradient id="accStripe" x1="0" y1="0" x2="1" y2="1">
                            <stop offset="0%" stopColor="#f43f5e" stopOpacity="0.65" />
                            <stop offset="100%" stopColor="#f43f5e" stopOpacity="0" />
                          </linearGradient>
                        </defs>
                        <polygon points="190,0 245,0 185,120 130,120" fill="url(#accStripe)" />
                        <polygon points="258,0 282,0 222,120 198,120" fill="#fb7185" fillOpacity="0.22" />
                        <path
                          d="M-10,96 C70,88 125,30 220,38 C265,42 295,28 330,18"
                          fill="none"
                          stroke="#fda4af"
                          strokeWidth="2.5"
                          strokeOpacity="0.55"
                        />
                      </svg>
                    )}
                    {sim.id === 'IRacing' && (
                      <svg
                        viewBox="0 0 320 120"
                        preserveAspectRatio="none"
                        className="absolute inset-0 w-full h-full opacity-45 pointer-events-none"
                        aria-hidden="true"
                      >
                        <g stroke="#38bdf8" strokeOpacity="0.2" strokeWidth="1">
                          <line x1="0" y1="30" x2="320" y2="30" />
                          <line x1="0" y1="60" x2="320" y2="60" />
                          <line x1="0" y1="90" x2="320" y2="90" />
                          <line x1="80" y1="0" x2="80" y2="120" />
                          <line x1="160" y1="0" x2="160" y2="120" />
                          <line x1="240" y1="0" x2="240" y2="120" />
                        </g>
                        <path
                          d="M0,92 L65,78 L125,84 L195,42 L255,48 L320,20"
                          fill="none"
                          stroke="#38bdf8"
                          strokeWidth="3"
                          strokeOpacity="0.7"
                        />
                        <circle cx="195" cy="42" r="4" fill="#7dd3fc" />
                      </svg>
                    )}
                    {sim.id === 'LMU' && (
                      <svg
                        viewBox="0 0 320 120"
                        preserveAspectRatio="none"
                        className="absolute inset-0 w-full h-full opacity-45 pointer-events-none"
                        aria-hidden="true"
                      >
                        <defs>
                          <radialGradient id="lmuGlow" cx="75%" cy="35%" r="55%">
                            <stop offset="0%" stopColor="#f59e0b" stopOpacity="0.55" />
                            <stop offset="100%" stopColor="#f59e0b" stopOpacity="0" />
                          </radialGradient>
                        </defs>
                        <rect width="320" height="120" fill="url(#lmuGlow)" />
                        <path
                          d="M-10,84 L110,84 C145,84 150,42 185,42 L330,42"
                          fill="none"
                          stroke="#fcd34d"
                          strokeWidth="3"
                          strokeOpacity="0.6"
                        />
                        <path
                          d="M-10,94 L114,94 C153,94 158,52 189,52 L330,52"
                          fill="none"
                          stroke="#fbbf24"
                          strokeWidth="1.5"
                          strokeDasharray="6 6"
                          strokeOpacity="0.45"
                        />
                      </svg>
                    )}
                    {sim.id === 'GranTurismo7' && (
                      <svg
                        viewBox="0 0 320 120"
                        preserveAspectRatio="none"
                        className="absolute inset-0 w-full h-full opacity-45 pointer-events-none"
                        aria-hidden="true"
                      >
                        <path
                          d="M-10,100 Q110,15 210,75 T330,24"
                          fill="none"
                          stroke="#22d3ee"
                          strokeWidth="3"
                          strokeOpacity="0.65"
                        />
                        <path
                          d="M-10,108 Q114,25 214,83 T330,34"
                          fill="none"
                          stroke="#67e8f9"
                          strokeWidth="1.5"
                          strokeOpacity="0.35"
                        />
                        <g fill="#e2e8f0" fillOpacity="0.16">
                          <rect x="260" y="76" width="12" height="12" />
                          <rect x="284" y="76" width="12" height="12" />
                          <rect x="272" y="88" width="12" height="12" />
                          <rect x="296" y="88" width="12" height="12" />
                          <rect x="260" y="100" width="12" height="12" />
                          <rect x="284" y="100" width="12" height="12" />
                        </g>
                      </svg>
                    )}

                    {/* Center Motorsport Monogram */}
                    <span
                      className={`relative z-10 text-3xl sm:text-4xl font-black tracking-tight select-none drop-shadow-md transition-transform duration-200 group-hover:scale-105 ${sim.accentText}`}
                    >
                      {sim.short}
                    </span>

                    {/* Top Corner Status Badges only */}
                    <div className="absolute top-2 left-2.5 right-2.5 z-10 flex items-center justify-between gap-2">
                      <span
                        className={`px-2 py-0.5 rounded-md text-[10px] font-extrabold uppercase tracking-wider bg-black/70 backdrop-blur border ${sim.accentBorder} ${sim.accentText}`}
                      >
                        {sim.short}
                      </span>

                      <div className="flex items-center gap-1.5">
                        {isSimHubActive && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-500 text-carbon-950 shadow">
                            <CheckCircle2 className="w-3 h-3" />
                            {tr('AKTIV IN SIMHUB', 'ACTIVE IN SIMHUB')}
                          </span>
                        )}
                        {!isSimHubActive && isFilterSelected && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-black/70 text-cyan-200 border border-cyan-400/50 backdrop-blur">
                            {tr('Im Picker aktiv', 'Active in picker')}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Zone 2: Dedicated Info Footer (always 100% readable on mobile & desktop!) */}
                  <div className="px-3.5 py-2.5 border-t border-carbon-800 bg-carbon-950 flex items-center justify-between gap-2 shrink-0">
                    <div className="min-w-0">
                      <div className="text-sm font-extrabold text-slate-100 leading-tight truncate">
                        {sim.name}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {sim.subtitle}
                      </div>
                    </div>
                    {isBusy && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500 text-carbon-950 text-xs font-bold shrink-0">
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        {tr('Wechselt...', 'Switching...')}
                      </span>
                    )}
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Footer Info */}
        <div className="px-4 sm:px-5 py-2.5 border-t border-carbon-800 bg-carbon-950/60 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
          <span>
            {tr(
              'Tipp: Im Session-Picker kannst du danach jederzeit frei nach anderen Spielen oder „Alle“ filtern, ohne SimHub umzuschalten.',
              'Tip: You can filter by other simulators or "All" inside the session picker at any time without switching SimHub.'
            )}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1 rounded-lg bg-carbon-800 border border-carbon-700 text-slate-200 hover:text-white font-semibold"
          >
            {tr('Schließen', 'Close')}
          </button>
        </div>
      </div>
    </div>
  )
}
