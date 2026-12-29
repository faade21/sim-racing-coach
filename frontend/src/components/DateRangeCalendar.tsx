import React, { useMemo, useState } from 'react'
import { Calendar, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, RotateCcw } from 'lucide-react'

interface Props {
  dateFrom: string
  dateTo: string
  onChange: (from: string, to: string) => void
  highlightDates?: Set<string>
}

const WEEKDAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
const MONTHS_DE = [
  'Januar',
  'Februar',
  'März',
  'April',
  'Mai',
  'Juni',
  'Juli',
  'August',
  'September',
  'Oktober',
  'November',
  'Dezember',
]

function toYmd(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function localDateOffset(offsetDays = 0): string {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  return toYmd(d)
}

function formatShortDe(ymd: string): string {
  if (!ymd || ymd.length < 10) return '—'
  const [y, m, d] = ymd.split('-')
  return `${d}.${m}.${y.slice(2)}`
}

export const DateRangeCalendar: React.FC<Props> = ({
  dateFrom,
  dateTo,
  onChange,
  highlightDates,
}) => {
  const todayYmd = useMemo(() => localDateOffset(0), [])
  const [open, setOpen] = useState(false)
  const [pickingEnd, setPickingEnd] = useState(false)
  const [draftFrom, setDraftFrom] = useState(dateFrom)
  const [draftTo, setDraftTo] = useState(dateTo)

  const initialAnchor = dateTo || dateFrom || todayYmd
  const [viewYear, setViewYear] = useState(() => Number(initialAnchor.slice(0, 4)) || new Date().getFullYear())
  const [viewMonth, setViewMonth] = useState(() => (Number(initialAnchor.slice(5, 7)) || new Date().getMonth() + 1) - 1)

  const presets = useMemo(
    () => [
      { label: 'Heute', from: localDateOffset(0), to: localDateOffset(0) },
      { label: '7T', from: localDateOffset(-6), to: localDateOffset(0) },
      { label: '14T', from: localDateOffset(-13), to: localDateOffset(0) },
      { label: '30T', from: localDateOffset(-29), to: localDateOffset(0) },
      { label: 'Alle', from: '', to: '' },
    ],
    []
  )

  const openCalendar = () => {
    if (!open) {
      setDraftFrom(dateFrom)
      setDraftTo(dateTo)
      setPickingEnd(false)
      const anchor = dateTo || dateFrom || todayYmd
      const y = Number(anchor.slice(0, 4))
      const m = Number(anchor.slice(5, 7)) - 1
      if (Number.isFinite(y) && Number.isFinite(m) && m >= 0 && m <= 11) {
        setViewYear(y)
        setViewMonth(m)
      }
    }
    setOpen((v) => !v)
  }

  const prevMonth = () => {
    if (viewMonth === 0) {
      setViewYear((y) => y - 1)
      setViewMonth(11)
    } else {
      setViewMonth((m) => m - 1)
    }
  }

  const nextMonth = () => {
    if (viewMonth === 11) {
      setViewYear((y) => y + 1)
      setViewMonth(0)
    } else {
      setViewMonth((m) => m + 1)
    }
  }

  const cells = useMemo(() => {
    const first = new Date(viewYear, viewMonth, 1)
    // Monday = 0 .. Sunday = 6
    const startOffset = (first.getDay() + 6) % 7
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate()
    const list: Array<{ ymd: string | null; day: number | null }> = []
    for (let i = 0; i < startOffset; i++) {
      list.push({ ymd: null, day: null })
    }
    for (let d = 1; d <= daysInMonth; d++) {
      const ymd = `${viewYear}-${String(viewMonth + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
      list.push({ ymd, day: d })
    }
    return list
  }, [viewYear, viewMonth])

  const handleDayClick = (ymd: string) => {
    if (!pickingEnd) {
      // First tap sets start (and previews single day until 2nd tap)
      setDraftFrom(ymd)
      setDraftTo(ymd)
      setPickingEnd(true)
    } else {
      // Second tap completes range (auto-swaps if user tapped earlier day)
      const [from, to] = ymd < draftFrom ? [ymd, draftFrom] : [draftFrom, ymd]
      setDraftFrom(from)
      setDraftTo(to)
      setPickingEnd(false)
      onChange(from, to)
    }
  }

  const activeRangeLabel = useMemo(() => {
    if (!dateFrom && !dateTo) return 'Gesamter Zeitraum'
    if (dateFrom && dateTo && dateFrom === dateTo) return formatShortDe(dateFrom)
    return `${formatShortDe(dateFrom)} – ${formatShortDe(dateTo)}`
  }, [dateFrom, dateTo])

  const activeFrom = open ? draftFrom : dateFrom
  const activeTo = open ? draftTo : dateTo

  return (
    <div className="space-y-2">
      {/* Compact Preset Pills + Calendar Trigger Button */}
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <button
          type="button"
          onClick={openCalendar}
          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition ${
            open
              ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400/60'
              : 'bg-carbon-950 text-slate-200 border-carbon-700 hover:border-cyan-400/50'
          }`}
        >
          <Calendar className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
          <span className="font-mono tabular-nums">{activeRangeLabel}</span>
          {open ? <ChevronUp className="w-3.5 h-3.5 opacity-75" /> : <ChevronDown className="w-3.5 h-3.5 opacity-75" />}
        </button>

        <div className="flex flex-wrap items-center gap-1">
          {presets.map((p) => {
            const active = dateFrom === p.from && dateTo === p.to
            return (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setDraftFrom(p.from)
                  setDraftTo(p.to)
                  setPickingEnd(false)
                  onChange(p.from, p.to)
                }}
                className={`px-2 py-1 rounded-md text-[11px] font-semibold border transition ${
                  active
                    ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
                    : 'bg-carbon-800 text-slate-400 border-carbon-700 hover:text-slate-200'
                }`}
              >
                {p.label}
              </button>
            )
          })}
        </div>
      </div>

      {/* Expandable Visual Month Calendar */}
      {open && (
        <div className="p-3 rounded-xl bg-carbon-950 border border-carbon-700 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={prevMonth}
              className="p-1.5 rounded-lg bg-carbon-900 border border-carbon-700 text-slate-300 hover:text-cyan-300 hover:border-cyan-400/40 transition"
              title="Vorheriger Monat"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <div className="text-xs font-bold text-slate-100">
              {MONTHS_DE[viewMonth]} {viewYear}
            </div>
            <button
              type="button"
              onClick={nextMonth}
              className="p-1.5 rounded-lg bg-carbon-900 border border-carbon-700 text-slate-300 hover:text-cyan-300 hover:border-cyan-400/40 transition"
              title="Nächster Monat"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-7 gap-1 text-center">
            {WEEKDAYS.map((w) => (
              <div key={w} className="text-[10px] font-bold uppercase text-slate-500 py-0.5">
                {w}
              </div>
            ))}
            {cells.map((cell, idx) => {
              if (!cell.ymd || cell.day === null) {
                return <div key={`empty-${idx}`} className="h-8" />
              }
              const isStart = Boolean(activeFrom && cell.ymd === activeFrom)
              const isEnd = Boolean(activeTo && cell.ymd === activeTo)
              const inRange = Boolean(
                activeFrom && activeTo && cell.ymd > activeFrom && cell.ymd < activeTo
              )
              const isToday = cell.ymd === todayYmd
              const hasSession = Boolean(highlightDates?.has(cell.ymd))

              return (
                <button
                  key={cell.ymd}
                  type="button"
                  onClick={() => handleDayClick(cell.ymd!)}
                  className={`relative h-8 rounded-lg text-xs font-mono tabular-nums transition flex flex-col items-center justify-center ${
                    isStart || isEnd
                      ? 'bg-cyan-500 text-carbon-950 font-extrabold shadow-sm'
                      : inRange
                        ? 'bg-cyan-500/20 text-cyan-200 font-semibold'
                        : isToday
                          ? 'bg-carbon-800 text-amber-300 font-bold border border-amber-400/50 hover:bg-carbon-700'
                          : 'text-slate-300 hover:bg-carbon-800'
                  }`}
                >
                  <span>{cell.day}</span>
                  {hasSession && (
                    <span
                      className={`w-1 h-1 rounded-full absolute bottom-0.5 ${
                        isStart || isEnd ? 'bg-carbon-950' : 'bg-cyan-400'
                      }`}
                    />
                  )}
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-carbon-800 text-[11px]">
            <span className="text-slate-400">
              {pickingEnd
                ? `Start: ${formatShortDe(draftFrom)} — jetzt Enddatum wählen`
                : activeFrom || activeTo
                  ? `${formatShortDe(activeFrom)} – ${formatShortDe(activeTo)}`
                  : 'Alle Tage aktiv'}
            </span>
            <div className="flex items-center gap-1.5">
              {pickingEnd && (
                <button
                  type="button"
                  onClick={() => {
                    setPickingEnd(false)
                    onChange(draftFrom, draftFrom)
                    setOpen(false)
                  }}
                  className="px-2.5 py-1 rounded-md bg-cyan-500/20 text-cyan-200 border border-cyan-400/50 font-semibold hover:bg-cyan-500/30 transition"
                >
                  Nur diesen Tag
                </button>
              )}
              {(dateFrom || dateTo) && (
                <button
                  type="button"
                  onClick={() => {
                    setDraftFrom('')
                    setDraftTo('')
                    setPickingEnd(false)
                    onChange('', '')
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-slate-100 transition"
                >
                  <RotateCcw className="w-3 h-3" />
                  Alle
                </button>
              )}
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="px-2.5 py-1 rounded-md bg-carbon-800 border border-carbon-700 text-slate-200 font-semibold hover:border-cyan-400/50 transition"
              >
                Fertig
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
