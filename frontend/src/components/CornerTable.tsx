import React, { useState } from 'react'
import { AlertTriangle, ArrowDownWideNarrow, ListOrdered } from 'lucide-react'
import type { CornerAnalysis } from '../types'

interface Props {
  corners: CornerAnalysis[]
  focusCornerIndices: Set<number>
  selectedCornerIndex: number | null
  onSelectCorner: (corner: CornerAnalysis | null) => void
}

export const CornerTable: React.FC<Props> = ({
  corners,
  focusCornerIndices,
  selectedCornerIndex,
  onSelectCorner,
}) => {
  const [sortByLoss, setSortByLoss] = useState(true)

  const sorted = [...corners].sort((a, b) =>
    sortByLoss ? b.time_loss_s - a.time_loss_s : a.corner_index - b.corner_index
  )

  return (
    <div className="bg-carbon-950/60 border border-carbon-800 rounded-lg flex flex-col overflow-hidden h-full">
      <div className="px-3 py-1.5 border-b border-carbon-800 flex items-center justify-between">
        <span className="text-[11px] font-semibold text-slate-300">Kurven-Details</span>
        <button
          onClick={() => setSortByLoss((v) => !v)}
          className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200 transition"
        >
          {sortByLoss ? (
            <>
              <ArrowDownWideNarrow className="w-3.5 h-3.5 text-rose-400" />
              Nach Zeitverlust
            </>
          ) : (
            <>
              <ListOrdered className="w-3.5 h-3.5 text-cyan-400" />
              Nach Streckenfolge
            </>
          )}
        </button>
      </div>

      <div className="overflow-x-auto max-h-60 overflow-y-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-carbon-800 text-[10px] uppercase tracking-wider text-slate-400">
            <tr>
              <th className="text-left px-3 py-1.5">Kurve</th>
              <th className="text-right px-2 py-1.5">Delta</th>
              <th className="text-right px-2 py-1.5">Bremspunkt</th>
              <th className="text-right px-2 py-1.5">Coasting</th>
              <th className="text-right px-2 py-1.5">Trail</th>
              <th className="text-right px-2 py-1.5">Apex km/h</th>
              <th className="text-left px-3 py-1.5">Hauptbefund</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-carbon-800">
            {sorted.map((c) => {
              const isSelected = selectedCornerIndex === c.corner_index
              const isFocus = focusCornerIndices.has(c.corner_index)
              const topIssue = c.issues[0]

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
                          HEBEL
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
                    className={`px-2 py-2 text-right font-mono tabular-nums ${
                      c.coasting_s >= 0.3 ? 'text-amber-300 font-semibold' : 'text-slate-300'
                    }`}
                  >
                    {c.coasting_s.toFixed(2)}s
                  </td>
                  <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300">
                    {c.trail_brake_score.toFixed(0)}
                  </td>
                  <td className="px-2 py-2 text-right font-mono tabular-nums text-slate-300 whitespace-nowrap">
                    {c.apex_speed_kmh.toFixed(0)}{' '}
                    <span className="text-slate-500">/ {c.ref_apex_speed_kmh.toFixed(0)}</span>
                  </td>
                  <td className="px-3 py-2 text-[11px] text-slate-300 max-w-xs truncate">
                    {topIssue ? (
                      <span className="inline-flex items-center gap-1">
                        <AlertTriangle
                          className={`w-3 h-3 shrink-0 ${
                            topIssue.severity === 'high' ? 'text-rose-400' : 'text-amber-400'
                          }`}
                        />
                        {topIssue.label}
                      </span>
                    ) : (
                      <span className="text-emerald-400/80">Sauber im Fenster</span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
