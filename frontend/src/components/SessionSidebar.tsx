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
import { useI18n } from '../i18n'
import { AuthImg } from './AuthMedia'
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

function formatSessionTimestamp(iso: string, locale: string, isDe: boolean): { short: string; full: string } {
  if (!iso) return { short: '', full: '' }
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return { short: '', full: '' }
  const dd = String(d.getDate()).padStart(2, '0')
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const hh = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return {
    short: isDe ? `${dd}.${mm}. ${hh}:${min}` : `${mm}/${dd} ${hh}:${min}`,
    full: d.toLocaleString(locale),
  }
}

function toLocalYmd(iso: string): string | null {
  if (!iso) return null
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function getIncidentBadge(tag: string, isDe: boolean): { label: string; cls: string } | null {
  const map: Record<string, { label: string; cls: string }> = {
    pit_in: { label: isDe ? 'BOX IN' : 'PIT IN', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
    pit_out: { label: isDe ? 'BOX OUT' : 'PIT OUT', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
    short_start_lap: { label: isDe ? 'START' : 'START', cls: 'bg-carbon-800 text-slate-300 border-carbon-600' },
    pit_stop: { label: isDe ? 'BOX IN/OUT' : 'PIT STOP', cls: 'bg-carbon-800 text-cyan-300 border-carbon-600' },
    spin: { label: isDe ? 'DREHER' : 'SPIN', cls: 'bg-rose-500/20 text-rose-300 border-rose-500/50' },
    off_track: { label: isDe ? 'ABFLUG' : 'OFF-TRACK', cls: 'bg-rose-500/20 text-rose-300 border-rose-500/50' },
    sector_outlier: { label: isDe ? 'AUSREISSER' : 'OUTLIER', cls: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  }
  return map[tag] || null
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
  const { isDe, locale, tr } = useI18n()
  const simFilters = useMemo(
    () => [
      { id: '', label: tr('Alle', 'All') },
      { id: 'AssettoCorsaCompetizione', label: 'ACC' },
      { id: 'IRacing', label: 'iRacing' },
      { id: 'LMU', label: 'LMU' },
      { id: 'GranTurismo7', label: 'GT7' },
    ],
    [tr]
  )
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
    if (driverFilter === '__unassigned__') parts.push(tr('Ohne Fahrer', 'No driver'))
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
  }, [gameFilter, driverFilter, trackFilter, carFilter, availableTracks, availableCars, tr])

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return

    setImportStatus(tr('Importiere...', 'Importing...'))
    try {
      const text = await file.text()
      const parsed = JSON.parse(text) as Record<string, unknown>
      const res = await api.importLap(parsed)
      setImportStatus(
        tr(
          `Geladen: ${res.driver_label} (${formatLapTime(res.lap_time_s)})`,
          `Loaded: ${res.driver_label} (${formatLapTime(res.lap_time_s)})`
        )
      )
      await onImportedLap(res.lap_id)
    } catch (err) {
      setImportStatus(
        `${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : tr('Ungültige Datei', 'Invalid file')}`
      )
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
            {tr(`Aktive Session (${sessions.length})`, `Active Session (${sessions.length})`)}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPickerOpen(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 transition"
              title={tr(
                'Alle Sessions durchsuchen & nach Spiel, Fahrer, Strecke, Auto oder Kalender filtern',
                'Browse sessions & filter by simulator, driver, track, car, or date range'
              )}
            >
              <SlidersHorizontal className="w-3 h-3 text-slate-400" />
              {tr('Wechseln', 'Switch')}
            </button>
            {onCollapse && (
              <button
                onClick={onCollapse}
                title={tr('Sessions-Spalte schließen', 'Collapse Sessions panel')}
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
              <AuthImg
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
                    {formatSessionTimestamp(selectedSession.started_at, locale, isDe).short} • {selectedSession.lap_count}
                    {tr('R', 'L')}
                    {selectedSession.driver_label ? ` • ${selectedSession.driver_label}` : ''}
                  </span>
                  <ChevronDown className="w-3.5 h-3.5 text-slate-400 group-hover:text-cyan-300 shrink-0" />
                </div>
              </>
            ) : (
              <div className="flex items-center justify-between gap-2 py-1">
                <span className="text-xs text-slate-400">
                  {sessions.length === 0
                    ? tr('Keine Sessions im Filter', 'No sessions match filter')
                    : tr('Session auswählen...', 'Select session...')}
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
                  {tr(`Session wählen (${sessions.length})`, `Select Session (${sessions.length})`)}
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
                    title={tr('Neue Demo-Session (ACC Spa) anlegen', 'Create demo session (ACC Spa)')}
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
                  {simFilters.map((f) => (
                    <button
                      key={f.id || 'all'}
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
                    title={tr('Alle Filter & Zeitraum zurücksetzen', 'Reset all filters & date range')}
                  >
                    <RotateCcw className="w-3 h-3 text-slate-400" />
                    {tr('Zurücksetzen', 'Reset')}
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <div className="flex items-center gap-1.5 bg-carbon-950 border border-carbon-700 rounded-lg px-2 py-1.5">
                  <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <select
                    value={driverFilter}
                    onChange={(e) => onDriverFilterChange(e.target.value)}
                    title={tr('Sessions nach Fahrer filtern', 'Filter sessions by driver')}
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">{tr('Alle Fahrer', 'All Drivers')}</option>
                    {(hasUnassignedDrivers || driverFilter === '__unassigned__') && (
                      <option value="__unassigned__" className="bg-carbon-900">{tr('Nicht angemeldet', 'Unassigned')}</option>
                    )}
                    {availableDrivers.map((drv) => (
                      <option key={drv} value={drv} className="bg-carbon-900">
                        {tr('Fahrer', 'Driver')}: {drv}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center gap-1.5 bg-carbon-950 border border-carbon-700 rounded-lg px-2 py-1.5">
                  <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  <select
                    value={trackFilter}
                    onChange={(e) => onTrackFilterChange(e.target.value)}
                    title={tr('Sessions nach Strecke filtern', 'Filter sessions by track')}
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">{tr('Alle Strecken', 'All Tracks')}</option>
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
                    title={tr('Sessions nach Auto filtern', 'Filter sessions by car')}
                    className="flex-1 min-w-0 bg-transparent text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="" className="bg-carbon-900">{tr('Alle Autos', 'All Cars')}</option>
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
                  {tr(
                    'Keine Sessions für diesen Filter / Zeitraum gefunden.',
                    'No sessions found for this filter / date range.'
                  )}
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
                          <AuthImg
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
                                      tr(
                                        `Session „${s.track_name || s.track_id}“ (${s.lap_count} Runden) wirklich löschen?`,
                                        `Permanently delete session "${s.track_name || s.track_id}" (${s.lap_count} laps)?`
                                      )
                                    )
                                  ) {
                                    onDeleteSession(s.id)
                                  }
                                }}
                                title={tr('Session dauerhaft löschen', 'Delete session permanently')}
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
                              title={`${tr('Gestartet', 'Started')}: ${formatSessionTimestamp(s.started_at, locale, isDe).full}`}
                            >
                              <Clock className="w-3 h-3 shrink-0" />
                              {formatSessionTimestamp(s.started_at, locale, isDe).short || '—'}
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
                                  {tr('Ohne Fahrer', 'No driver')}
                                </span>
                                {canEdit && activeDriverUsername && (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      onAssignSessionDriver(s.id, activeDriverUsername)
                                    }}
                                    title={tr(
                                      `Session „${activeDriverUsername}“ zuweisen`,
                                      `Assign session to "${activeDriverUsername}"`
                                    )}
                                    className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-carbon-700 text-cyan-300 hover:bg-cyan-500/20 transition shrink-0"
                                  >
                                    <UserCheck className="w-3 h-3" />
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                          <span className="shrink-0">
                            {s.lap_count}{tr('R', 'L')} • {(s.track_length_m / 1000).toFixed(1)}km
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
            {tr('Referenzrunde', 'Reference Lap')}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onOpenReferenceLibrary}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-carbon-800 border border-carbon-600 text-[11px] font-semibold text-slate-200 hover:border-cyan-400/70 transition"
              title={tr(
                'Referenz-Bibliothek verwalten (Reifen, LW, Tuning-Notizen)',
                'Manage Reference Library (tyres, setup & notes)'
              )}
            >
              <Bookmark className="w-3 h-3 text-amber-400" />
              {tr(`Bibliothek (${importedReferences.length})`, `Library (${importedReferences.length})`)}
            </button>
            {canEdit && (
              <>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1 p-1 rounded bg-carbon-800 border border-carbon-600 text-slate-300 hover:border-cyan-400/70 hover:text-cyan-300 transition"
                  title={tr(
                    'Geteilte Runde (.coachlap.json) direkt als Referenz importieren',
                    'Import shared lap (.coachlap.json) directly as reference'
                  )}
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

        {/* Prominent Active Reference Banner (shown when Library, Manual, or All-Time PB is active — no driver name) */}
        {(() => {
          const activeLibRef =
            referenceLapId !== null
              ? importedReferences.find((r) => r.lap_id === referenceLapId) || null
              : null
          const activeSessionRef =
            referenceLapId !== null && !activeLibRef
              ? laps.find((l) => l.id === referenceLapId) || null
              : null
          const showBanner = Boolean(activeLibRef || activeSessionRef || referenceMode === 'all_time_best')
          if (!showBanner) return null

          const fmtRefDate = (iso?: string | null) => {
            if (!iso) return '—'
            const d = new Date(iso)
            if (Number.isNaN(d.getTime())) return '—'
            return d.toLocaleString(locale, {
              day: '2-digit',
              month: '2-digit',
              year: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })
          }

          const badgeText = activeLibRef
            ? tr('BIBLIOTHEK', 'LIBRARY')
            : activeSessionRef
              ? tr(`RUNDE #${activeSessionRef.lap_number}`, `LAP #${activeSessionRef.lap_number}`)
              : 'ALL-TIME PB'

          const lapTimeStr = activeLibRef
            ? formatLapTime(activeLibRef.lap_time_s)
            : activeSessionRef
              ? formatLapTime(activeSessionRef.lap_time_s)
              : tr('Beste Runde (Auto)', 'Fastest Lap (Auto)')

          const dateStr = activeLibRef
            ? fmtRefDate(activeLibRef.created_at)
            : activeSessionRef
              ? fmtRefDate(activeSessionRef.created_at)
              : null

          return (
            <div className="mb-2 p-2.5 rounded-lg bg-carbon-950 border border-amber-500/45 space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wider bg-amber-500/20 text-amber-300 border border-amber-500/40">
                      {badgeText}
                    </span>
                    <span className="font-mono font-bold text-xs text-amber-200 tabular-nums">
                      {lapTimeStr}
                    </span>
                  </div>
                  {dateStr && (
                    <div className="mt-1 flex items-center gap-1 text-[10px] text-slate-400">
                      <Clock className="w-3 h-3 shrink-0 text-slate-500" />
                      <span className="truncate">
                        {tr('Gefahren:', 'Recorded:')} {dateStr}
                      </span>
                    </div>
                  )}
                  {activeLibRef && (
                    <div className="mt-0.5 text-[10px] text-slate-400 truncate">
                      {activeLibRef.track_name} • {activeLibRef.car_model}
                    </div>
                  )}
                  {activeLibRef?.reference_notes && (
                    <div className="mt-1 text-[10px] text-amber-200/90 bg-amber-500/10 border border-amber-500/25 rounded px-1.5 py-0.5 truncate">
                      {activeLibRef.reference_notes}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    onSelectReferenceLap(null)
                    onReferenceModeChange('session_best')
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-carbon-800 border border-carbon-600 text-[10px] font-semibold text-slate-200 hover:border-cyan-400/70 hover:text-cyan-200 transition shrink-0"
                  title={tr(
                    'Referenz entladen (zurück auf Session PB)',
                    'Unload reference (revert to Session PB)'
                  )}
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>{tr('Entladen', 'Unload')}</span>
                </button>
              </div>
            </div>
          )
        })()}

        <select
          value={referenceLapId ?? ''}
          onChange={(e) => onSelectReferenceLap(e.target.value ? Number(e.target.value) : null)}
          className="w-full bg-carbon-800 border border-carbon-700 rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
        >
          <option value="">
            {tr('Automatisch', 'Automatic')} ({referenceMode === 'session_best' ? 'Session PB' : 'All-Time PB'})
          </option>
          <optgroup label={tr('Runden dieser Session', 'Laps in this session')}>
            {laps.map((l) => (
              <option key={l.id} value={l.id}>
                {tr('Runde', 'Lap')} #{l.lap_number} — {formatLapTime(l.lap_time_s)}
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
            const fmtShortDate = (iso?: string) => {
              if (!iso) return ''
              const d = new Date(iso)
              return Number.isNaN(d.getTime())
                ? ''
                : ` • ${d.toLocaleDateString(locale, { day: '2-digit', month: '2-digit', year: '2-digit' })}`
            }
            const fmtOpt = (r: ImportedReferenceLap) =>
              `★ ${formatLapTime(r.lap_time_s)}${fmtShortDate(r.created_at)}${
                r.reference_notes ? ` (${r.reference_notes.slice(0, 24)})` : ''
              }`
            return (
              <>
                {matching.length > 0 && (
                  <optgroup label={tr('★ Referenz-Bibliothek (diese Strecke)', '★ Reference Library (this track)')}>
                    {matching.map((r) => (
                      <option key={r.lap_id} value={r.lap_id}>
                        {fmtOpt(r)}
                      </option>
                    ))}
                  </optgroup>
                )}
                {others.length > 0 && (
                  <optgroup label={tr('Referenz-Bibliothek (weitere)', 'Reference Library (other tracks)')}>
                    {others.map((r) => (
                      <option key={r.lap_id} value={r.lap_id}>
                        [{r.track_name}] {formatLapTime(r.lap_time_s)}{fmtShortDate(r.created_at)}
                      </option>
                    ))}
                  </optgroup>
                )}
              </>
            )
          })()}
        </select>

        {importStatus && (
          <p className="mt-1.5 text-[10px] text-cyan-300 truncate">{importStatus}</p>
        )}
      </div>

      {/* Lap List with Export Button */}
      <div className="px-3 py-2 border-b border-carbon-700 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
        <span className="flex items-center gap-1">
          <Flag className="w-3.5 h-3.5 text-cyan-400" />
          {tr('Gefahrene Runden', 'Recorded Laps')}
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
            const incBadge = lap.incident_tag ? getIncidentBadge(lap.incident_tag, isDe) : null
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
                      {tr('Runde', 'Lap')} {lap.lap_number}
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
                        {tr('UNGÜLTIG', 'INVALID')}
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
                      Max {lap.max_speed_kmh.toFixed(0)} km/h • {tr('Reifen', 'Tyres')} {lap.avg_tyre_temp_c.toFixed(0)}°C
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
                        title={tr(
                          'Diese Runde in die Referenz-Bibliothek speichern (mit Kommentar für Reifen, LW & Tuning)',
                          'Save this lap to the Reference Library (with tyre & setup notes)'
                        )}
                        className="p-1 rounded text-slate-500 hover:text-amber-300 hover:bg-amber-500/10 opacity-70 group-hover:opacity-100 transition"
                      >
                        <Star className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <a
                      href={api.exportLapUrl(lap.id)}
                      download
                      onClick={(e) => e.stopPropagation()}
                      title={tr(
                        'Runde als .coachlap.json zum Teilen exportieren',
                        'Export lap as .coachlap.json for sharing'
                      )}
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
