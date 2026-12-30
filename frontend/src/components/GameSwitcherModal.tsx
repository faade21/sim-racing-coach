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
  const [failedLogos, setFailedLogos] = useState<Record<string, boolean>>({})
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

        {/* Large 2x2 Simulator Banner Tiles (Clean 2-zone cards: pure banner on top, readable footer below!) */}
        <div className="p-4 sm:p-5 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 gap-3.5 sm:gap-4">
          {SIMULATORS.map((sim) => {
            const normId = normalizeGameKey(sim.id)
            const isSimHubActive = Boolean(activeSimHubNorm && activeSimHubNorm === normId)
            const isFilterSelected = Boolean(activeFilterNorm && activeFilterNorm === normId)
            const isBusy = switchingId === sim.id
            const showBanner = !failedLogos[sim.id]

            return (
              <button
                key={sim.id}
                type="button"
                disabled={switchingId !== null}
                onClick={() => handleTileClick(sim)}
                className={`group rounded-2xl overflow-hidden text-left border-2 transition-all duration-150 focus:outline-none disabled:opacity-60 flex flex-col bg-carbon-950 shadow-lg ${
                  isSimHubActive
                    ? 'border-emerald-400 shadow-emerald-500/15 ring-1 ring-emerald-400/40'
                    : 'border-carbon-700 hover:border-cyan-400/80 hover:scale-[1.01]'
                }`}
              >
                {/* Zone 1: Pure, unobstructed Game Logo Banner */}
                <div className="relative w-full h-32 sm:h-36 overflow-hidden bg-carbon-900 shrink-0">
                  {showBanner ? (
                    <img
                      src={`/api/simhub/game-logo/${sim.id}`}
                      alt={sim.name}
                      onError={() => setFailedLogos((prev) => ({ ...prev, [sim.id]: true }))}
                      className="w-full h-full object-cover object-center transition-transform duration-300 group-hover:scale-105"
                    />
                  ) : (
                    <div className={`w-full h-full bg-gradient-to-br ${sim.gradient} flex items-center justify-center`}>
                      <span
                        className={`text-5xl font-black tracking-tighter opacity-35 select-none ${sim.accentText}`}
                      >
                        {sim.short}
                      </span>
                    </div>
                  )}

                  {/* Top Corner Status Badges only (never touching the center logo text!) */}
                  <div className="absolute top-2.5 left-2.5 right-2.5 flex items-center justify-between gap-2">
                    <span
                      className={`px-2 py-0.5 rounded-md text-[10px] font-extrabold uppercase tracking-wider bg-black/75 backdrop-blur border ${sim.accentBorder} ${sim.accentText}`}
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
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-black/75 text-cyan-200 border border-cyan-400/50 backdrop-blur">
                          {tr('Im Picker aktiv', 'Active in picker')}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Zone 2: Dedicated Dark Info Footer (zero text overlap with the logo!) */}
                <div className="px-3.5 py-2.5 border-t border-carbon-800 bg-carbon-950 flex items-center justify-between gap-2">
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
