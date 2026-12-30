import React, { useState } from 'react'
import { AlertTriangle, ArrowDownWideNarrow, Gauge, ListOrdered } from 'lucide-react'
import { useI18n } from '../i18n'
import type { CornerAnalysis, StraightAnalysis } from '../types'

interface Props {
  corners: CornerAnalysis[]
  straights: StraightAnalysis[]
  focusCornerIndices: Set<number>
  selectedCornerIndex: number | null
  selectedStraightIndex: number | null
  onSelectCorner: (corner: CornerAnalysis | null) => void
  onSelectStraight: (straight: StraightAnalysis | null) => void
}

export const CornerTable: React.FC<Props> = ({
  corners,
  straights,
  focusCornerIndices,
  selectedCornerIndex,
  selectedStraightIndex,
  onSelectCorner,
  onSelectStraight,
}) => {
  const { tr } = useI18n()
  const [sortByLoss, setSortByLoss] = useState(true)
  const [tab, setTab] = useState<'corners' | 'straights'>('corners')

  const sortedCorners = [...corners].sort((a, b) =>
    sortByLoss ? b.time_loss_s - a.time_loss_s : a.corner_index - b.corner_index
  )

  const sortedStraights = [...straights].sort((a, b) =>
    sortByLoss ? b.time_loss_s - a.time_loss_s : a.straight_index - b.straight_index
  )

  const straightIssuesCount = straights.filter((s) => s.cause_code !== 'clean').length

  return (
    <div className="bg-carbon-950/60 border border-carbon-800 rounded-lg flex flex-col overflow-hidden h-full">
      <div className="px-3 py-1.5 border-b border-carbon-800 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setTab('corners')}
            className={`px-2 py-0.5 rounded text-[11px] font-semibold transition ${
              tab === 'corners'
                ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-500/40'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {tr(`Kurven (${corners.length})`, `Corners (${corners.length})`)}
          </button>
          <button
            type="button"
            onClick={() => setTab('straights')}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold transition ${
              tab === 'straights'
                ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-500/40'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Gauge className="w-3 h-3" />
            {tr(`Geraden (${straights.length})`, `Straights (${straights.length})`)}
            {straightIssuesCount > 0 && (
              <span
                className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0"
                title={tr(
                  `${straightIssuesCount} Gerade(n) mit Auffälligkeiten`,
                  `${straightIssuesCount} straight(s) with findings`
                )}
              />
            )}
          </button>
        </div>

        <button
          onClick={() => setSortByLoss((v) => !v)}
          className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200 transition"
        >
          {sortByLoss ? (
            <>
              <ArrowDownWideNarrow className="w-3.5 h-3.5 text-rose-400" />
              {tr('Nach Zeitverlust', 'By time loss')}
            </>
          ) : (
            <>
              <ListOrdered className="w-3.5 h-3.5 text-cyan-400" />
              {tr('Nach Streckenfolge', 'By track order')}
            </>
          )}
        </button>
      </div>

      <div className="overflow-x-auto max-h-60 overflow-y-auto">
        {tab === 'corners' ? (
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-carbon-800 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="text-left px-3 py-1.5">{tr('Kurve', 'Corner')}</th>
                <th className="text-right px-2 py-1.5">Delta</th>
                <th className="text-right px-2 py-1.5">{tr('Bremspunkt', 'Brake Pt.')}</th>
                <th className="text-right px-2 py-1.5">{tr('Gang', 'Gear')}</th>
                <th className="text-right px-2 py-1.5">Coasting</th>
                <th className="text-right px-2 py-1.5">Apex km/h</th>
                <th className="text-left px-3 py-1.5">{tr('Hauptbefund', 'Key Finding')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-carbon-800">
              {sortedCorners.map((c) => {
                const isSelected = selectedCornerIndex === c.corner_index
                const isFocus = focusCornerIndices.has(c.corner_index)
                const topIssue = c.issues[0]
                const gearDiff =
                  c.apex_gear && c.ref_apex_gear && c.apex_gear !== c.ref_apex_gear

                return (
                  <tr
                    key={c.corner_index}
                    onClick={() => onSelectCorner(isSelected ? null : c)}
                    className={`cursor-pointer transition ${
                      isSelected
                        ? 'bg-cyan-500/20'
                        : isFocus
                          ? 'bg-rose-500/5 hover:bg-rose-500/10'
                          : 'hover:bg-carbon-800/70'
                    }`}
                  >
                    <td className="px-3 py-2 font-medium text-slate-100 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-4 h-4 rounded-full bg-carbon-700 text-[10px] inline-flex items-center justify-center text-slate-300">
                          {c.corner_index}
                        </span>
                        {c.name}
                        {isFocus && (
                          <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-rose-500/20 text-rose-300 border border-rose-500/40">
                            {tr('HEBEL', 'FOCUS')}
                          </span>
                        )}
                      </span>
                    </td>
                    <td
                      className={`px-2 py-2 text-right font-mono tabular-nums font-semibold ${
                        c.time_loss_s >= 0.15
                          ? 'text-rose-400'
                          : c.time_loss_s > 0.03
                            ? 'text-amber-300'
                            : 'text-emerald-400'
                      }`}
                    >
                      {c.time_loss_s > 0 ? '+' : ''}
                      {c.time_loss_s.toFixed(3)}s
                    </td>
                    <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300">
                      {c.brake_point_delta_m !== null
                        ? `${c.brake_point_delta_m > 0 ? '+' : ''}${c.brake_point_delta_m.toFixed(0)} m`
                        : '—'}
                    </td>
                    <td
                      className={`px-2 py-2 text-right font-mono tabular-nums whitespace-nowrap ${
                        gearDiff ? 'text-amber-300 font-bold' : 'text-slate-300'
                      }`}
                      title={
                        c.min_rpm
                          ? `${tr('Apex-Drehzahl', 'Apex RPM')}: ${c.min_rpm.toFixed(0)} RPM (Ref: ${(c.ref_min_rpm ?? 0).toFixed(0)} RPM)`
                          : undefined
                      }
                    >
                      {c.apex_gear ? (
                        <>
                          {c.apex_gear}G
                          {gearDiff && (
                            <span className="text-[10px] text-slate-400 font-normal">
                              /{c.ref_apex_gear}G
                            </span>
                          )}
                        </>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td
                      className={`px-2 py-2 text-right font-mono tabular-nums ${
                        c.coasting_s >= 0.3 ? 'text-amber-300 font-semibold' : 'text-slate-300'
                      }`}
                    >
                      {c.coasting_s.toFixed(2)}s
                    </td>
                    <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300 whitespace-nowrap">
                      {c.apex_speed_kmh.toFixed(0)}{' '}
                      <span className="text-slate-500">/ {c.ref_apex_speed_kmh.toFixed(0)}</span>
                    </td>
                    <td className="px-3 py-2 text-[11px] text-slate-300 max-w-xs truncate">
                      {topIssue ? (
                        <span className="inline-flex items-center gap-1" title={topIssue.detail}>
                          <AlertTriangle
                            className={`w-3 h-3 shrink-0 ${
                              topIssue.severity === 'high' ? 'text-rose-400' : 'text-amber-400'
                            }`}
                          />
                          {topIssue.label}
                        </span>
                      ) : (
                        <span className="text-emerald-400/80">{tr('Sauber im Fenster', 'Clean in window')}</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : sortedStraights.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-500">
            {tr(
              'Keine langen Vollgas-Geraden (≥ 260 m) auf dieser Strecke erkannt.',
              'No long full-throttle straights (≥ 260 m) detected on this track.'
            )}
          </div>
        ) : (
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-carbon-800 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="text-left px-3 py-1.5">{tr('Gerade (Länge)', 'Straight (Length)')}</th>
                <th className="text-right px-2 py-1.5">Delta</th>
                <th className="text-right px-2 py-1.5">Entry km/h</th>
                <th className="text-right px-2 py-1.5">Vmax km/h</th>
                <th className="text-right px-2 py-1.5">{tr('Schalt-RPM', 'Shift RPM')}</th>
                <th className="text-left px-3 py-1.5">{tr('Ursache', 'Cause')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-carbon-800">
              {sortedStraights.map((st) => {
                const isSelected = selectedStraightIndex === st.straight_index
                const badgeCls =
                  st.cause_code === 'clean'
                    ? 'text-emerald-400/90'
                    : st.cause_code === 'exit_carry'
                      ? 'text-amber-300'
                      : st.cause_code === 'shift_rpm'
                        ? 'text-violet-300'
                        : 'text-rose-300'

                return (
                  <tr
                    key={st.straight_index}
                    onClick={() => onSelectStraight(isSelected ? null : st)}
                    className={`cursor-pointer transition ${
                      isSelected ? 'bg-cyan-500/20' : 'hover:bg-carbon-800/70'
                    }`}
                  >
                    <td className="px-3 py-2 font-medium text-slate-100 whitespace-nowrap">
                      <span>{st.name}</span>
                      <span className="ml-1.5 text-[10px] font-mono text-slate-500">
                        {st.length_m.toFixed(0)} m
                      </span>
                    </td>
                    <td
                      className={`px-2 py-2 text-right font-mono tabular-nums font-semibold ${
                        st.time_loss_s >= 0.12
                          ? 'text-rose-400'
                          : st.time_loss_s > 0.03
                            ? 'text-amber-300'
                            : 'text-emerald-400'
                      }`}
                    >
                      {st.time_loss_s > 0 ? '+' : ''}
                      {st.time_loss_s.toFixed(3)}s
                    </td>
                    <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300 whitespace-nowrap">
                      {st.entry_speed_kmh.toFixed(0)}{' '}
                      <span className="text-slate-500">/ {st.ref_entry_speed_kmh.toFixed(0)}</span>
                    </td>
                    <td className="px-2 py-2 text-right font-mono tabular-nums whitespace-nowrap">
                      <span className="text-slate-100">{st.top_speed_kmh.toFixed(0)}</span>{' '}
                      <span
                        className={`text-[10px] ${
                          st.top_speed_delta_kmh <= -2
                            ? 'text-rose-400'
                            : st.top_speed_delta_kmh >= 2
                              ? 'text-emerald-400'
                              : 'text-slate-500'
                        }`}
                      >
                        ({st.top_speed_delta_kmh > 0 ? '+' : ''}
                        {st.top_speed_delta_kmh.toFixed(1)})
                      </span>
                    </td>
                    <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300 whitespace-nowrap">
                      {st.avg_upshift_rpm !== null ? (
                        <>
                          {st.avg_upshift_rpm.toFixed(0)}
                          {st.upshift_rpm_delta !== null && Math.abs(st.upshift_rpm_delta) >= 100 && (
                            <span className="text-[10px] text-violet-300 ml-1">
                              ({st.upshift_rpm_delta > 0 ? '+' : ''}
                              {st.upshift_rpm_delta.toFixed(0)})
                            </span>
                          )}
                        </>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className={`px-3 py-2 text-[11px] max-w-xs truncate ${badgeCls}`} title={st.cause_detail}>
                      {st.cause_label}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
