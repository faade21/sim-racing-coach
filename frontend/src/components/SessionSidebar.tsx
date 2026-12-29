import React, { useMemo, useRef, useState } from 'react'
import {
  Bookmark,
  Car,
  ChevronDown,
  Clock,
  Download,
  Flag,
  Gauge,
  MapPin,
  PanelLeftClose,
  PlusCircle,
  RotateCcw,
  SlidersHorizontal,
  Star,
  Trash2,
  Trophy,
  Upload,
  User,
  UserCheck,
  UserX,
  X,
} from 'lucide-react'
import { api, formatDelta, formatLapTime, makeCarSlug, shortGameBadge } from '../api'
import type { ImportedReferenceLap, LapSummary, SessionSummary } from '../types'
import { DateRangeCalendar } from './DateRangeCalendar'

interface Props {
  sessions: SessionSummary[]
  carGarage: Record<string, string>
  selectedSessionId: number | null
  laps: LapSummary[]
  importedReferences: ImportedReferenceLap[]
  selectedLapId: number | null
  referenceLapId: number | null
  referenceMode: 'session_best' | 'all_time_best'
  gameFilter: string
  driverFilter: string
  trackFilter: string
  carFilter: string
  dateFrom: string
  dateTo: string
  availableDrivers: string[]
  hasUnassignedDrivers: boolean
  availableTracks: Array<{ track_id: string; track_name: string; count: number }>
  availableCars: Array<{ car_id: string; car_model: string; count: number }>
  activeDriverUsername: string
  onGameFilterChange: (game: string) => void
  onDriverFilterChange: (driver: string) => void
  onTrackFilterChange: (trackId: string) => void
  onCarFilterChange: (carId: string) => void
  onDateRangeChange: (dateFrom: string, dateTo: string) => void
  onSelectSession: (sessionId: number) => void
  onAssignSessionDriver: (sessionId: number, driverLabel: string) => Promise<void>
  onDeleteSession: (sessionId: number) => Promise<void>
  onSelectLap: (lapId: number) => void
  onSelectReferenceLap: (lapId: number | null) => void
  onReferenceModeChange: (mode: 'session_best' | 'all_time_best') => void
  onOpenReferenceLibrary: () => void
  onPromoteLapToReference: (lap: LapSummary) => void
  onCreateDemo: () => void
  onImportedLap: (lapId: number) => Promise<void>
  onCollapse?: () => void
  canEdit: boolean
  fullWidth?: boolean
}

const SIM_FILTERS = [
  { id: '', label: 'Alle' },
  { id: 'AssettoCorsaCompetizione', label: 'ACC' },
  { id: 'IRacing', label: 'iRacing' },
  { id: 'LMU', label: 'LMU' },
  { id: 'GranTurismo7', label: 'GT7' },
]

function formatSessionTimestamp(iso: string): { short: string; full: string } {
  if (!iso) return { short: '', full: '' }
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return { short: '', full: '' }
  const dd = String(d.getDate()).padStart(2, '0')
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const hh = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return {
    short: `${dd}.${mm}. ${hh}:${min}`,
    full: d.toLocaleString('de-DE'),
  }
}

function toLocalYmd(iso: string): string | null {
  if (!iso) return null
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const INCIDENT_BADGES: Record<string, { label: string; cls: string }> = {
  pit_in: { label: 'BOX IN', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
  pit_out: { label: 'BOX OUT', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
  pit_stop: { label: 'BOX IN/OUT', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
  spin: { label: 'DREHER', cls: 'bg-rose-500/20 text-rose-300 border-rose-500/50' },
  off_track: { label: 'ABFLUG', cls: 'bg-rose-500/20 text-rose-300 border-rose-500/50' },
  sector_outlier: { label: 'AUSREISSER', cls: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
}

function formatSectorMini(sec: number | null): string {
  if (sec === null || !Number.isFinite(sec) || sec <= 0) return '—'
  return sec.toFixed(2)
}

export const SessionSidebar: React.FC<Props> = ({
  sessions,
  carGarage,
  selectedSessionId,
  laps,
  importedReferences,
  selectedLapId,
  referenceLapId,
  referenceMode,
  gameFilter,
  driverFilter,
  trackFilter,
  carFilter,
  dateFrom,
  dateTo,
  availableDrivers,
  hasUnassignedDrivers,
  availableTracks,
  availableCars,
  activeDriverUsername,
  onGameFilterChange,
  onDriverFilterChange,
  onTrackFilterChange,
  onCarFilterChange,
  onDateRangeChange,
  onSelectSession,
  onAssignSessionDriver,
  onDeleteSession,
  onSelectLap,
  onSelectReferenceLap,
  onReferenceModeChange,
  onOpenReferenceLibrary,
  onPromoteLapToReference,
  onCreateDemo,
  onImportedLap,
  onCollapse,
  canEdit,
  fullWidth = false,
}) => {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [importStatus, setImportStatus] = useState<string | null>(null)
  const [pickerOpen, setPickerOpen] = useState(false)

  const selectedSession = useMemo(
    () => sessions.find((s) => s.id === selectedSessionId) ?? null,
    [sessions, selectedSessionId]
  )

  const sessionHighlightDates = useMemo(() => {
    const set = new Set<string>()
    for (const s of sessions) {
      const ymd = toLocalYmd(s.started_at)
      if (ymd) set.add(ymd)
    }
    return set
  }, [sessions])

  const activeFilterSummary = useMemo(() => {
    const parts: string[] = []
    if (gameFilter) parts.push(shortGameBadge(gameFilter))
    if (driverFilter === '__unassigned__') parts.push('Ohne Fahrer')
    else if (driverFilter) parts.push(driverFilter)
    if (trackFilter) {
      const t = availableTracks.find((x) => x.track_id === trackFilter)
      parts.push(t?.track_name || trackFilter)
    }
    if (carFilter) {
      const c = availableCars.find((x) => x.car_id === carFilter)
      parts.push(c?.car_model || carFilter)
    }
    return parts
  }, [gameFilter, driverFilter, trackFilter, carFilter, availableTracks, availableCars])

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return

    setImportStatus('Importiere...')
    try {
      const text = await file.text()
      const parsed = JSON.parse(text) as Record<string, unknown>
      const res = await api.importLap(parsed)
      setImportStatus(`Geladen: ${res.driver_label} (${formatLapTime(res.lap_time_s)})`)
      await onImportedLap(res.lap_id)
    } catch (err) {
      setImportStatus(`Fehler: ${err instanceof Error ? err.message : 'Ungültige Datei'}`)
    }
  }

  const activeCarThumb = selectedSession
    ? carGarage[makeCarSlug(selectedSession.car_model, selectedSession.car_id)]
    : undefined

  return (
    <aside
      className={`${
        fullWidth ? 'w-full' : 'w-80 shrink-0 border-r border-carbon-700'
      } bg-carbon-900 flex flex-col h-full overflow-hidden`}
    >
      {/* Compact Active Session Picker Trigger (frees ~400px for Laps & Reference!) */}
      <div className="p-3 border-b border-carbon-700 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Aktive Session ({sessions.length})
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPickerOpen(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
              title="Alle Sessions durchsuchen & nach Spiel, Fahrer, Strecke, Auto oder Kalender filtern"
            >
              <SlidersHorizontal className="w-3 h-3 text-slate-400" />
              Wechseln
            </button>
            {onCollapse && (
              <button
                onClick={onCollapse}
                title="Sessions-Spalte schließen"
                className="p-1 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
              >
                <PanelLeftClose className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        <button
          type="button"
          onClick={() => setPickerOpen(true)}
          className="w-full text-left p-2.5 rounded-xl bg-carbon-950 border border-carbon-700 hover:border-cyan-400/60 transition flex items-center gap-2.5 group"
        >
          <div className="w-12 h-8 rounded-md overflow-hidden bg-carbon-900 border border-carbon-700 shrink-0 flex items-center justify-center">
            {activeCarThumb ? (
              <img
                src={activeCarThumb}
                alt={selectedSession?.car_model || ''}
                className="w-full h-full object-cover"
              />
            ) : (
              <Car className="w-4 h-4 text-slate-500" />
            )}
          </div>
          <div className="flex-1 min-w-0">
            {selectedSession ? (
              <>
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-xs font-bold text-slate-100 truncate">
                    {selectedSession.track_name || selectedSession.track_id}
                  </span>
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-carbon-800 text-cyan-300 shrink-0">
                    {shortGameBadge(selectedSession.game)}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-1.5 text-[11px] text-slate-400 mt-0.5">
                  <span className="truncate">{selectedSession.car_model}</span>
                  <span className="font-mono tabular-nums text-amber-300 shrink-0">
                    {formatLapTime(selectedSession.best_lap_time_s)}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-1.5 text-[10px] text-slate-500 mt-0.5">
                  <span className="truncate">
                    {formatSessionTimestamp(selectedSession.started_at).short} • {selectedSession.lap_count}R
                    {selectedSession.driver_label ? ` • ${selectedSession.driver_label}` : ''}
                  </span>
                  <ChevronDown className="w-3.5 h-3.5 text-slate-400 group-hover:text-cyan-300 shrink-0" />
                </div>
              </>
            ) : (
              <div className="flex items-center justify-between gap-2 py-1">
                <span className="text-xs text-slate-400">
                  {sessions.length === 0 ? 'Keine Sessions im Filter' : 'Session auswählen...'}
                </span>
                <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
              </div>
            )}
          </div>
        </button>

        {activeFilterSummary.length > 0 && (
          <div className="flex flex-wrap items-center gap-1 text-[10px] text-slate-400">
            <span className="text-slate-500">Filter:</span>
            <span className="truncate">{activeFilterSummary.join(' • ')}</span>
          </div>
        )}
      </div>

      {/* Full Session Picker & Filter Overlay (Spacious on Smartphone, Tablet & Desktop) */}
      {pickerOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setPickerOpen(false)}
        >
          <div
            className="w-full sm:max-w-xl bg-carbon-900 border border-carbon-600 rounded-t-2xl sm:rounded-2xl shadow-2xl flex flex-col max-h-[90dvh] overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Overlay Header */}
            <div className="px-4 py-3 border-b border-carbon-700 bg-carbon-950/70 flex items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-2">
                <SlidersHorizontal className="w-4 h-4 text-cyan-400" />
                <span className="text-sm font-bold text-slate-100">
                  Session wählen ({sessions.length})
                </span>
              </div>
              <div className="flex items-center gap-2">
                {canEdit && (
                  <button
                    type="button"
                    onClick={() => {
                      onCreateDemo()
                      setPickerOpen(false)
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-500/40 hover:bg-cyan-500/25 transition"
                    title="Neue Demo-Session (ACC Spa) anlegen"
                  >
                    <PlusCircle className="w-3.5 h-3.5" />
                    Demo
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setPickerOpen(false)}
                  className="p-1.5 rounded-lg bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Filter Area (Simulator, Driver, Track, Car & Visual Month Calendar) */}
            <div className="p-3.5 border-b border-carbon-700 space-y-2.5 bg-carbon-900 shrink-0 overflow-y-auto max-h-[52dvh]">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex flex-wrap gap-1.5">
                  {SIM_FILTERS.map((f) => (
                    <button
                      key={f.label}
                      type="button"
                      onClick={() => onGameFilterChange(f.id)}
                      className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition ${
                        gameFilter === f.id
                          ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/50'
                          : 'bg-carbon-800 text-slate-400 border border-carbon-700 hover:text-slate-200'
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
                {(gameFilter || driverFilter || trackFilter || carFilter || dateFrom || dateTo) && (
                  <button
                    type="button"
                    onClick={() => {
                      onGameFilterChange('')
                      onDriverFilterChange('')
                      onTrackFilterChange('')
                      onCarFilterChange('')
                      onDateRangeChange('', '')
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-300 border border-carbon-600 hover:border-cyan-400/70 hover:text-slate-100 transition"
                    title="Alle Filter & Zeitraum zurücksetzen"
                  >
                    <RotateCcw className="w-3 h-3 text-slate-400" />
                    Zurücksetzen
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <div className="flex items-center gap-1.5 bg-carbon-950 border border-carbon-700 rounded-lg px-2 py-1.5">
                  <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <select
                    value={driverFilter}
                    onChange={(e) => onDriverFilterChange(e.target.value)}
                    title="Sessions nach Fahrer filtern"
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">Alle Fahrer</option>
                    {(hasUnassignedDrivers || driverFilter === '__unassigned__') && (
                      <option value="__unassigned__" className="bg-carbon-900">Nicht angemeldet</option>
                    )}
                    {availableDrivers.map((drv) => (
                      <option key={drv} value={drv} className="bg-carbon-900">
                        Fahrer: {drv}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center gap-1.5 bg-carbon-950 border border-carbon-700 rounded-lg px-2 py-1.5">
                  <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <select
                    value={trackFilter}
                    onChange={(e) => onTrackFilterChange(e.target.value)}
                    title="Sessions nach Strecke filtern"
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">Alle Strecken</option>
                    {availableTracks.map((t) => (
                      <option key={t.track_id} value={t.track_id} className="bg-carbon-900">
                        {t.track_name} ({t.count})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center gap-1.5 bg-carbon-950 border border-carbon-700 rounded-lg px-2 py-1.5">
                  <Car className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <select
                    value={carFilter}
                    onChange={(e) => onCarFilterChange(e.target.value)}
                    title="Sessions nach Auto filtern"
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">Alle Autos</option>
                    {availableCars.map((c) => (
                      <option key={c.car_id} value={c.car_id} className="bg-carbon-900">
                        {c.car_model} ({c.count})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Visual Month Calendar Date Range Picker */}
              <DateRangeCalendar
                dateFrom={dateFrom}
                dateTo={dateTo}
                onChange={onDateRangeChange}
                highlightDates={sessionHighlightDates}
              />
            </div>

            {/* Spacious Scrollable Session List */}
            <div className="flex-1 overflow-y-auto divide-y divide-carbon-800">
              {sessions.length === 0 ? (
                <div className="p-8 text-xs text-slate-500 text-center">
                  Keine Sessions für diesen Filter / Zeitraum gefunden.
                </div>
              ) : (
                sessions.map((s) => {
                  const active = s.id === selectedSessionId
                  const carThumb = carGarage[makeCarSlug(s.car_model, s.car_id)]
                  return (
                    <div
                      key={s.id}
                      onClick={() => {
                        onSelectSession(s.id)
                        setPickerOpen(false)
                      }}
                      className={`group px-4 py-3 cursor-pointer transition flex items-center gap-3 ${
                        active
                          ? 'bg-cyan-500/10 border-l-4 border-l-cyan-400'
                          : 'hover:bg-carbon-800/70 border-l-4 border-l-transparent'
                      }`}
                    >
                      <div className="w-14 h-9 rounded-md overflow-hidden bg-carbon-950 border border-carbon-700 shrink-0 flex items-center justify-center">
                        {carThumb ? (
                          <img
                            src={carThumb}
                            alt={s.car_model}
                            className="w-full h-full object-cover"
                            loading="lazy"
                          />
                        ) : (
                          <Car className="w-4 h-4 text-slate-600" />
                        )}
                      </div>

                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs sm:text-sm font-semibold text-slate-100 truncate">
                            {s.track_name || s.track_id}
                          </span>
                          <div className="flex items-center gap-1.5 shrink-0">
                            {s.is_imported && (
                              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/15 text-amber-300 border border-amber-500/40">
                                REF
                              </span>
                            )}
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-carbon-700 text-cyan-300">
                              {shortGameBadge(s.game)}
                            </span>
                            {canEdit && (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation()
                                  if (
                                    window.confirm(
                                      `Session „${s.track_name || s.track_id}“ (${s.lap_count} Runden) wirklich löschen?`
                                    )
                                  ) {
                                    onDeleteSession(s.id)
                                  }
                                }}
                                title="Session dauerhaft löschen"
                                className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 transition"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="mt-0.5 flex items-center justify-between text-xs text-slate-400">
                          <span className="truncate">{s.car_model}</span>
                          <span className="tabular-nums font-mono text-amber-400 shrink-0 ml-2 font-semibold">
                            {formatLapTime(s.best_lap_time_s)}
                          </span>
                        </div>

                        <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-slate-500">
                          <div className="flex items-center gap-2 min-w-0">
                            <span
                              className="inline-flex items-center gap-1 tabular-nums shrink-0"
                              title={`Gestartet: ${formatSessionTimestamp(s.started_at).full}`}
                            >
                              <Clock className="w-3 h-3 shrink-0" />
                              {formatSessionTimestamp(s.started_at).short || '—'}
                            </span>
                            {s.driver_label ? (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/30 truncate max-w-[140px]">
                                <User className="w-2.5 h-2.5 shrink-0" />
                                <span className="truncate">{s.driver_label}</span>
                              </span>
                            ) : (
                              <>
                                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-300/90 border border-amber-500/30 shrink-0">
                                  <UserX className="w-2.5 h-2.5 shrink-0" />
                                  Ohne Fahrer
                                </span>
                                {canEdit && activeDriverUsername && (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      onAssignSessionDriver(s.id, activeDriverUsername)
                                    }}
                                    title={`Session „${activeDriverUsername}“ zuweisen`}
                                    className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-carbon-700 text-cyan-300 hover:bg-cyan-500/20 transition shrink-0"
                                  >
                                    <UserCheck className="w-3 h-3" />
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                          <span className="shrink-0">
                            {s.lap_count}R • {(s.track_length_m / 1000).toFixed(1)}km
                            {s.is_demo ? ' • Demo' : ''}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* Reference Selector + Library Manager + Import Button */}
      <div className="p-3 border-b border-carbon-700 bg-carbon-900/80">
        <div className="flex items-center justify-between mb-1.5 gap-1">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <Trophy className="w-3.5 h-3.5 text-amber-400" />
            Referenzrunde
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenReferenceLibrary}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-carbon-800 border border-carbon-600 text-[11px] font-semibold text-slate-200 hover:border-cyan-400/70 transition"
              title="Referenz-Bibliothek verwalten (Reifen, LW, Tuning-Notizen)"
            >
              <Bookmark className="w-3 h-3 text-amber-400" />
              Bibliothek ({importedReferences.length})
            </button>
            {canEdit && (
              <>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1 p-1 rounded bg-carbon-800 border border-carbon-600 text-slate-300 hover:border-cyan-400/70 hover:text-cyan-300 transition"
                  title="Geteilte Runde (.coachlap.json) direkt als Referenz importieren"
                >
                  <Upload className="w-3 h-3" />
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,.coachlap.json"
                  onChange={handleFileSelected}
                  className="hidden"
                />
              </>
            )}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5 mb-2">
          <button
            onClick={() => {
              onSelectReferenceLap(null)
              onReferenceModeChange('session_best')
            }}
            className={`py-1 rounded text-[11px] font-semibold border transition ${
              referenceLapId === null && referenceMode === 'session_best'
                ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
                : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
            }`}
          >
            Session PB
          </button>
          <button
            onClick={() => {
              onSelectReferenceLap(null)
              onReferenceModeChange('all_time_best')
            }}
            className={`py-1 rounded text-[11px] font-semibold border transition ${
              referenceLapId === null && referenceMode === 'all_time_best'
                ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
                : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
            }`}
          >
            All-Time PB
          </button>
        </div>

        <select
          value={referenceLapId ?? ''}
          onChange={(e) => onSelectReferenceLap(e.target.value ? Number(e.target.value) : null)}
          className="w-full bg-carbon-800 border border-carbon-700 rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
        >
          <option value="">Automatisch ({referenceMode === 'session_best' ? 'Session PB' : 'All-Time PB'})</option>
          <optgroup label="Runden dieser Session">
            {laps.map((l) => (
              <option key={l.id} value={l.id}>
                Runde #{l.lap_number} — {formatLapTime(l.lap_time_s)}
              </option>
            ))}
          </optgroup>
          {importedReferences.length > 0 && (() => {
            const activeSess = sessions.find((s) => s.id === selectedSessionId) || null
            const matching = activeSess
              ? importedReferences.filter(
                  (r) =>
                    r.track_id.toLowerCase() === activeSess.track_id.toLowerCase() ||
                    r.track_name.toLowerCase() === activeSess.track_name.toLowerCase()
                )
              : []
            const matchIds = new Set(matching.map((m) => m.lap_id))
            const others = importedReferences.filter((r) => !matchIds.has(r.lap_id))
            const fmtOpt = (r: ImportedReferenceLap) =>
              `★ ${r.driver_label || r.track_name} — ${formatLapTime(r.lap_time_s)}${
                r.reference_notes ? ` (${r.reference_notes.slice(0, 28)})` : ''
              }`
            return (
              <>
                {matching.length > 0 && (
                  <optgroup label="★ Referenz-Bibliothek (diese Strecke)">
                    {matching.map((r) => (
                      <option key={r.lap_id} value={r.lap_id}>
                        {fmtOpt(r)}
                      </option>
                    ))}
                  </optgroup>
                )}
                {others.length > 0 && (
                  <optgroup label="Referenz-Bibliothek (weitere)">
                    {others.map((r) => (
                      <option key={r.lap_id} value={r.lap_id}>
                        [{r.track_name}] {r.driver_label || 'Ref'} — {formatLapTime(r.lap_time_s)}
                      </option>
                    ))}
                  </optgroup>
                )}
              </>
            )
          })()}
        </select>

        {importStatus && (
          <p className="mt-1.5 text-[10px] text-violet-300 truncate">{importStatus}</p>
        )}
      </div>

      {/* Lap List with Export Button */}
      <div className="px-3 py-2 border-b border-carbon-700 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
        <span className="flex items-center gap-1">
          <Flag className="w-3.5 h-3.5 text-cyan-400" />
          Gefahrene Runden
        </span>
        <span className="flex items-center gap-1 text-[10px] text-slate-500 normal-case">
          <Gauge className="w-3 h-3" /> Delta / Export
        </span>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-carbon-800">
        {(() => {
          const validLaps = laps.filter((l) => l.is_valid && !l.is_outlap && !l.is_inlap)
          const pool = validLaps.length > 0 ? validLaps : laps
          const minSec = (vals: Array<number | null>) => {
            const clean = vals.filter((v): v is number => v !== null && v >= 3)
            return clean.length > 0 ? Math.min(...clean) : null
          }
          const bestS1 = minSec(pool.map((l) => l.s1_s))
          const bestS2 = minSec(pool.map((l) => l.s2_s))
          const bestS3 = minSec(pool.map((l) => l.s3_s))

          return laps.map((lap) => {
            const isSelected = lap.id === selectedLapId
            const isBest = lap.delta_to_best_s !== null && Math.abs(lap.delta_to_best_s) < 0.001 && lap.is_valid
            const incBadge = lap.incident_tag ? INCIDENT_BADGES[lap.incident_tag] : null
            const hasSectors = lap.s1_s !== null && lap.s2_s !== null && lap.s3_s !== null
            const isPurple = (val: number | null, best: number | null) =>
              val !== null && best !== null && val <= best + 0.005

            return (
              <div
                key={lap.id}
                onClick={() => onSelectLap(lap.id)}
                className={`group px-3 py-2 flex items-center justify-between cursor-pointer transition ${
                  isSelected
                    ? 'bg-cyan-500/15 border-l-2 border-l-cyan-400'
                    : 'hover:bg-carbon-800/60 border-l-2 border-l-transparent'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-xs font-semibold text-slate-200 tabular-nums">
                      Runde {lap.lap_number}
                    </span>
                    {isBest && (
                      <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40">
                        PB
                      </span>
                    )}
                    {incBadge && (
                      <span
                        title={lap.incident_detail || incBadge.label}
                        className={`px-1.5 py-0.2 rounded text-[9px] font-bold border ${incBadge.cls}`}
                      >
                        {incBadge.label}
                      </span>
                    )}
                    {!lap.is_valid && !incBadge && (
                      <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-rose-500/20 text-rose-300">
                        UNGÜLTIG
                      </span>
                    )}
                  </div>
                  {hasSectors ? (
                    <div className="text-[10px] font-mono tabular-nums mt-0.5 flex items-center gap-1.5 text-slate-400">
                      <span className={isPurple(lap.s1_s, bestS1) ? 'text-fuchsia-300 font-bold' : ''}>
                        S1 {formatSectorMini(lap.s1_s)}
                      </span>
                      <span className="text-slate-600">·</span>
                      <span className={isPurple(lap.s2_s, bestS2) ? 'text-fuchsia-300 font-bold' : ''}>
                        S2 {formatSectorMini(lap.s2_s)}
                      </span>
                      <span className="text-slate-600">·</span>
                      <span className={isPurple(lap.s3_s, bestS3) ? 'text-fuchsia-300 font-bold' : ''}>
                        S3 {formatSectorMini(lap.s3_s)}
                      </span>
                    </div>
                  ) : (
                    <div className="text-[10px] text-slate-500 tabular-nums mt-0.5">
                      Max {lap.max_speed_kmh.toFixed(0)} km/h • Reifen {lap.avg_tyre_temp_c.toFixed(0)}°C
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <div className="text-right font-mono tabular-nums">
                    <div className="text-xs font-semibold text-slate-100">
                      {formatLapTime(lap.lap_time_s)}
                    </div>
                    <div
                      className={`text-[11px] ${
                        isBest
                          ? 'text-amber-400'
                          : (lap.delta_to_best_s ?? 0) > 0.4
                            ? 'text-rose-400'
                            : 'text-emerald-400'
                      }`}
                    >
                      {isBest ? 'Best' : formatDelta(lap.delta_to_best_s)}
                    </div>
                  </div>
                  <div className="flex items-center gap-0.5">
                    {canEdit && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onPromoteLapToReference(lap)
                        }}
                        title="Diese Runde in die Referenz-Bibliothek speichern (mit Kommentar für Reifen, LW & Tuning)"
                        className="p-1 rounded text-slate-500 hover:text-amber-300 hover:bg-amber-500/10 opacity-70 group-hover:opacity-100 transition"
                      >
                        <Star className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <a
                      href={api.exportLapUrl(lap.id)}
                      download
                      onClick={(e) => e.stopPropagation()}
                      title="Runde als .coachlap.json zum Teilen exportieren"
                      className="p-1 rounded text-slate-500 hover:text-cyan-300 hover:bg-cyan-500/10 opacity-70 group-hover:opacity-100 transition"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </div>
              </div>
            )
          })
        })()}
      </div>
    </aside>
  )
}
