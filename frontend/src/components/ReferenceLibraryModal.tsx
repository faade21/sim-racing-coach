import React, { useMemo, useRef, useState } from 'react'
import {
  Bookmark,
  Check,
  Clock,
  Download,
  Edit3,
  RotateCcw,
  Star,
  Trash2,
  Trophy,
  Upload,
  X,
} from 'lucide-react'
import { api, formatLapTime, shortGameBadge } from '../api'
import { useI18n } from '../i18n'
import type { ImportedReferenceLap, LapSummary, SessionSummary } from '../types'

interface Props {
  references: ImportedReferenceLap[]
  activeSession: SessionSummary | null
  activeReferenceLapId: number | null
  promoteTarget: { lap: LapSummary; session: SessionSummary } | null
  canEdit: boolean
  onClose: () => void
  onSelectReference: (lapId: number | null) => void
  onChanged: (selectLapId?: number) => Promise<void>
  onClearPromoteTarget: () => void
}

export const ReferenceLibraryModal: React.FC<Props> = ({
  references,
  activeSession,
  activeReferenceLapId,
  promoteTarget,
  canEdit,
  onClose,
  onSelectReference,
  onChanged,
  onClearPromoteTarget,
}) => {
  const { locale, tr } = useI18n()
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [onlyMatching, setOnlyMatching] = useState(false)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Promote-to-library form state
  const [promoteLabel, setPromoteLabel] = useState(() =>
    promoteTarget
      ? `${promoteTarget.session.driver_label || 'PB'} – R${promoteTarget.lap.lap_number}`
      : ''
  )
  const [promoteNotes, setPromoteNotes] = useState('')

  // Inline edit state for an existing reference
  const [editingSessionId, setEditingSessionId] = useState<number | null>(null)
  const [editLabel, setEditLabel] = useState('')
  const [editNotes, setEditNotes] = useState('')

  // Optional label/note when importing external .coachlap.json
  const [importNotes, setImportNotes] = useState('')

  const isTrackMatch = (ref: ImportedReferenceLap) => {
    if (!activeSession) return false
    return (
      ref.track_id.toLowerCase() === activeSession.track_id.toLowerCase() ||
      ref.track_name.toLowerCase() === activeSession.track_name.toLowerCase()
    )
  }

  const isCarMatch = (ref: ImportedReferenceLap) => {
    if (!activeSession) return false
    return (
      (ref.car_id && ref.car_id.toLowerCase() === activeSession.car_id.toLowerCase()) ||
      ref.car_model.toLowerCase() === activeSession.car_model.toLowerCase()
    )
  }

  const sortedRefs = useMemo(() => {
    const scored = references.map((r) => {
      const tm = isTrackMatch(r)
      const cm = isCarMatch(r)
      const score = (tm ? 2 : 0) + (cm ? 1 : 0)
      return { r, tm, cm, score }
    })
    const filtered = onlyMatching && activeSession ? scored.filter((x) => x.tm) : scored
    return filtered.sort((a, b) => b.score - a.score || a.r.lap_time_s - b.r.lap_time_s)
  }, [references, activeSession, onlyMatching])

  const handlePromoteSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!promoteTarget) return
    setBusy(true)
    setStatusMsg(null)
    try {
      const res = await api.promoteLapToReference(
        promoteTarget.lap.id,
        promoteLabel.trim() || `${promoteTarget.session.driver_label || 'PB'} – L${promoteTarget.lap.lap_number}`,
        promoteNotes.trim()
      )
      setStatusMsg(
        tr(
          `In Referenz-Bibliothek gespeichert: ${res.driver_label} (${formatLapTime(res.lap_time_s)})`,
          `Saved to Reference Library: ${res.driver_label} (${formatLapTime(res.lap_time_s)})`
        )
      )
      setPromoteNotes('')
      onClearPromoteTarget()
      await onChanged(res.lap_id)
    } catch (err) {
      setStatusMsg(`${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setBusy(false)
    }
  }

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setBusy(true)
    setStatusMsg(tr('Importiere .coachlap.json...', 'Importing .coachlap.json...'))
    try {
      const parsed = JSON.parse(await file.text()) as Record<string, unknown>
      if (importNotes.trim()) {
        parsed.reference_notes = importNotes.trim()
      }
      const res = await api.importLap(parsed)
      setStatusMsg(
        tr(
          `Importiert: ${res.driver_label} — ${res.track_name} (${formatLapTime(res.lap_time_s)})`,
          `Imported: ${res.driver_label} — ${res.track_name} (${formatLapTime(res.lap_time_s)})`
        )
      )
      setImportNotes('')
      await onChanged(res.lap_id)
    } catch (err) {
      setStatusMsg(
        `${tr('Import-Fehler', 'Import error')}: ${err instanceof Error ? err.message : tr('Ungültige Datei', 'Invalid file')}`
      )
    } finally {
      setBusy(false)
    }
  }

  const startEdit = (ref: ImportedReferenceLap) => {
    setEditingSessionId(ref.session_id)
    setEditLabel(ref.driver_label || '')
    setEditNotes(ref.reference_notes || '')
  }

  const saveEdit = async (sessionId: number) => {
    setBusy(true)
    try {
      await api.updateReferenceLap(
        sessionId,
        editLabel.trim() || tr('Referenz', 'Reference'),
        editNotes.trim()
      )
      setEditingSessionId(null)
      await onChanged()
    } catch (err) {
      setStatusMsg(`${tr('Speicher-Fehler', 'Save error')}: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (ref: ImportedReferenceLap) => {
    if (
      !window.confirm(
        tr(
          `Referenz „${ref.driver_label}“ (${ref.track_name}) dauerhaft entfernen?`,
          `Permanently remove reference "${ref.driver_label}" (${ref.track_name})?`
        )
      )
    )
      return
    setBusy(true)
    try {
      await api.deleteReferenceLap(ref.session_id)
      await onChanged()
    } catch (err) {
      setStatusMsg(`${tr('Lösch-Fehler', 'Delete error')}: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-carbon-900 border border-carbon-700 rounded-xl w-full max-w-3xl max-h-[88vh] flex flex-col overflow-hidden shadow-2xl">
        {/* Header */}
        <div className="px-4 py-3 border-b border-carbon-700 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bookmark className="w-4 h-4 text-amber-400" />
            <h2 className="text-sm font-bold text-slate-100">
              {tr(`Referenz-Bibliothek (${references.length})`, `Reference Library (${references.length})`)}
            </h2>
            {activeSession && (
              <span className="text-[11px] text-slate-400 hidden sm:inline">
                • {tr('Aktiv', 'Active')}: {activeSession.track_name} ({activeSession.car_model})
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-4 overflow-y-auto space-y-4 flex-1">
          {/* Promote Own Lap Form (when user clicked Star on a lap!) */}
          {promoteTarget && canEdit && (
            <form
              onSubmit={handlePromoteSubmit}
              className="p-3.5 rounded-lg bg-amber-500/10 border border-amber-500/40 space-y-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-bold text-amber-200">
                  <Star className="w-4 h-4 text-amber-400 fill-amber-400/40" />
                  {tr(
                    `Runde #${promoteTarget.lap.lap_number} (${formatLapTime(promoteTarget.lap.lap_time_s)}) in Referenz-Bibliothek speichern`,
                    `Save Lap #${promoteTarget.lap.lap_number} (${formatLapTime(promoteTarget.lap.lap_time_s)}) to Reference Library`
                  )}
                </div>
                <button
                  type="button"
                  onClick={onClearPromoteTarget}
                  className="text-[11px] text-slate-400 hover:text-slate-200"
                >
                  {tr('Abbrechen', 'Cancel')}
                </button>
              </div>
              <div className="text-[11px] text-slate-300">
                {promoteTarget.session.track_name} • {promoteTarget.session.car_model}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <label className="block text-[10px] uppercase text-slate-400 mb-1">
                    {tr('Referenz-Name / Fahrer', 'Reference Name / Driver')}
                  </label>
                  <input
                    type="text"
                    value={promoteLabel}
                    onChange={(e) => setPromoteLabel(e.target.value)}
                    placeholder={tr('z.B. PB Christian – Renntrimm', 'e.g. PB Alex – Race trim')}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-amber-400"
                  />
                </div>
                <div>
                  <label className="block text-[10px] uppercase text-slate-400 mb-1">
                    {tr('Kommentar (Reifen, LW / Druck, Flügel, Tuning)', 'Notes (Tyres, Pressure, Aero, Setup)')}
                  </label>
                  <input
                    type="text"
                    value={promoteNotes}
                    onChange={(e) => setPromoteNotes(e.target.value)}
                    placeholder={tr('z.B. Reifen RM, BoP an, Flügel 15/30, BB +1', 'e.g. RM tyres, BoP on, Wing 15/30, BB +1')}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-amber-400"
                  />
                </div>
              </div>

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-bold bg-amber-500 text-black hover:bg-amber-400 disabled:opacity-50 transition"
                >
                  <Star className="w-3.5 h-3.5" />
                  {tr('Als Referenz speichern', 'Save as Reference')}
                </button>
              </div>
            </form>
          )}

          {/* External .coachlap.json Import Bar */}
          {canEdit && (
            <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800 flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={importNotes}
                onChange={(e) => setImportNotes(e.target.value)}
                placeholder={tr(
                  'Optionaler Kommentar für Import (Reifen, LW, Setup, Quelle...)',
                  'Optional import note (tyres, setup, source...)'
                )}
                className="flex-1 min-w-[220px] bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 disabled:opacity-50 transition"
              >
                <Upload className="w-3.5 h-3.5 text-cyan-400" />
                {tr('.coachlap.json importieren', 'Import .coachlap.json')}
              </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".json,.coachlap.json"
                onChange={handleImportFile}
                className="hidden"
              />
            </div>
          )}

          {statusMsg && (
            <div className="px-3 py-1.5 rounded bg-cyan-500/10 border border-cyan-500/30 text-xs text-cyan-200">
              {statusMsg}
            </div>
          )}

          {/* Filter toggle */}
          {activeSession && (
            <div className="flex items-center justify-between text-xs">
              <span className="text-slate-400">
                {tr(
                  'Gespeicherte Benchmarks & importierte Fremdrunden (getrennt von deinen Sessions)',
                  'Saved benchmarks & imported reference laps (kept separate from your sessions)'
                )}
              </span>
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={onlyMatching}
                  onChange={(e) => setOnlyMatching(e.target.checked)}
                  className="accent-cyan-400"
                />
                {tr(`Nur aktuelle Strecke (${activeSession.track_name})`, `Current track only (${activeSession.track_name})`)}
              </label>
            </div>
          )}

          {/* References List */}
          {sortedRefs.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500 border border-dashed border-carbon-700 rounded-lg">
              {tr(
                'Noch keine Referenzen in der Bibliothek. Klicke in der Rundenliste links auf den ★ Stern bei einer guten Runde oder importiere eine .coachlap.json-Datei.',
                'No references in the library yet. Click the ★ star next to a lap in the sidebar or import a .coachlap.json file.'
              )}
            </div>
          ) : (
            <div className="space-y-2">
              {sortedRefs.map(({ r, tm, cm }) => {
                const isEditing = editingSessionId === r.session_id
                const isActiveRef = activeReferenceLapId === r.lap_id
                return (
                  <div
                    key={r.session_id}
                    className={`p-3 rounded-lg border transition ${
                      isActiveRef
                        ? 'bg-amber-500/10 border-amber-400/60'
                        : tm
                          ? 'bg-carbon-950 border-cyan-500/30'
                          : 'bg-carbon-950/70 border-carbon-800'
                    }`}
                  >
                    {isEditing ? (
                      <div className="space-y-2">
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          <input
                            type="text"
                            value={editLabel}
                            onChange={(e) => setEditLabel(e.target.value)}
                            placeholder={tr('Label / Fahrer', 'Label / Driver')}
                            className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1 text-xs text-slate-100"
                          />
                          <input
                            type="text"
                            value={editNotes}
                            onChange={(e) => setEditNotes(e.target.value)}
                            placeholder={tr('Reifen, LW, Tuning, Settings...', 'Tyres, Pressure, Setup, Notes...')}
                            className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1 text-xs text-slate-100"
                          />
                        </div>
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => setEditingSessionId(null)}
                            className="px-2.5 py-1 rounded text-xs text-slate-400 hover:text-slate-200"
                          >
                            {tr('Abbrechen', 'Cancel')}
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => saveEdit(r.session_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-semibold bg-emerald-500/20 text-emerald-200 border border-emerald-500/40 hover:bg-emerald-500/30"
                          >
                            <Check className="w-3.5 h-3.5" />
                            {tr('Speichern', 'Save')}
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-carbon-800 text-cyan-300 border border-carbon-700">
                              {shortGameBadge(r.game)}
                            </span>
                            <span className="text-xs font-bold text-slate-100">
                              {r.driver_label || tr('Referenz', 'Reference')}
                            </span>
                            {tm && cm && (
                              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                                {tr('EXAKTER MATCH', 'EXACT MATCH')}
                              </span>
                            )}
                            {tm && !cm && (
                              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                                {tr('GLEICHE STRECKE', 'SAME TRACK')}
                              </span>
                            )}
                            {isActiveRef && (
                              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40">
                                {tr('AKTIV', 'ACTIVE')}
                              </span>
                            )}
                          </div>

                          <div className="text-[11px] text-slate-300 flex flex-wrap items-center gap-x-2 gap-y-0.5">
                            <span>
                              {r.track_name} • <span className="text-slate-400">{r.car_model}</span>
                            </span>
                            {r.created_at && !Number.isNaN(new Date(r.created_at).getTime()) && (
                              <span className="inline-flex items-center gap-1 text-[10px] text-slate-400">
                                <Clock className="w-3 h-3 text-slate-500" />
                                {new Date(r.created_at).toLocaleString(locale, {
                                  day: '2-digit',
                                  month: '2-digit',
                                  year: 'numeric',
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })}
                              </span>
                            )}
                          </div>

                          {r.reference_notes ? (
                            <div className="text-[11px] text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded px-2 py-1 inline-block">
                              {r.reference_notes}
                            </div>
                          ) : (
                            <div className="text-[10px] text-slate-500 italic">
                              {tr(
                                'Kein Kommentar (Reifen / LW / Tuning über Stift-Icon nachtragbar)',
                                'No notes (add tyres / setup via the edit icon)'
                              )}
                            </div>
                          )}

                          {r.s1_s && r.s2_s && r.s3_s && (
                            <div className="text-[10px] font-mono text-slate-400">
                              S1 {r.s1_s.toFixed(2)}s · S2 {r.s2_s.toFixed(2)}s · S3 {r.s3_s.toFixed(2)}s
                              {r.max_speed_kmh ? ` • Vmax ${r.max_speed_kmh.toFixed(0)} km/h` : ''}
                            </div>
                          )}
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <div className="text-right font-mono tabular-nums mr-1">
                            <div className="text-sm font-bold text-amber-300">
                              {formatLapTime(r.lap_time_s)}
                            </div>
                          </div>

                          {isActiveRef ? (
                            <button
                              type="button"
                              onClick={() => {
                                onSelectReference(null)
                              }}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded text-xs font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 hover:text-cyan-200 transition"
                              title={tr('Aktive Referenz entladen (zurück auf Session PB)', 'Unload active reference (back to Session PB)')}
                            >
                              <RotateCcw className="w-3.5 h-3.5" />
                              {tr('Entladen', 'Unload')}
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                onSelectReference(r.lap_id)
                                onClose()
                              }}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded text-xs font-semibold bg-cyan-500/20 text-cyan-200 border border-cyan-500/40 hover:bg-cyan-500/30 transition"
                              title={tr('Als aktive Vergleichs-Referenz laden', 'Load as active comparison reference')}
                            >
                              <Trophy className="w-3.5 h-3.5" />
                              {tr('Laden', 'Load')}
                            </button>
                          )}

                          <a
                            href={api.exportLapUrl(r.lap_id)}
                            download
                            className="p-1.5 rounded text-slate-400 hover:text-cyan-300 hover:bg-carbon-800 transition"
                            title={tr('Als .coachlap.json exportieren', 'Export as .coachlap.json')}
                          >
                            <Download className="w-3.5 h-3.5" />
                          </a>

                          {canEdit && (
                            <>
                              <button
                                type="button"
                                onClick={() => startEdit(r)}
                                className="p-1.5 rounded text-slate-400 hover:text-amber-300 hover:bg-carbon-800 transition"
                                title={tr('Label & Kommentar (Reifen/LW/Tuning) bearbeiten', 'Edit label & setup notes')}
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDelete(r)}
                                className="p-1.5 rounded text-slate-400 hover:text-rose-400 hover:bg-carbon-800 transition"
                                title={tr('Aus Referenz-Bibliothek löschen', 'Delete from Reference Library')}
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
