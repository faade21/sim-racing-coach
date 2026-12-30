import React from 'react'
import { useI18n } from '../i18n'
import type { RaceConfig } from '../types'

export type TyreCompoundKey = NonNullable<RaceConfig['tyre_compound_override']>

interface Props {
  value: TyreCompoundKey
  onChange: (next: TyreCompoundKey) => void
  gridClassName?: string
}

export const TyreCompoundSelector: React.FC<Props> = ({
  value,
  onChange,
  gridClassName = 'grid-cols-2 sm:grid-cols-3',
}) => {
  const { tr } = useI18n()

  const options = [
    {
      id: 'hard' as const,
      code: 'RH',
      label: tr('Hart', 'Hard'),
      ring: '#ffffff',
      ringOutline: '#64748b',
      activeCls:
        'tyre-btn-hard-active bg-slate-100/15 border-slate-200 text-slate-100 shadow-[0_0_12px_rgba(248,250,252,0.18)]',
    },
    {
      id: 'medium' as const,
      code: 'RM',
      label: tr('Mittel', 'Med'),
      ring: '#facc15',
      ringOutline: '#a16207',
      activeCls:
        'bg-amber-400/20 border-amber-400 text-amber-200 shadow-[0_0_12px_rgba(250,204,21,0.22)]',
    },
    {
      id: 'soft' as const,
      code: 'RS',
      label: tr('Weich', 'Soft'),
      ring: '#f43f5e',
      ringOutline: '#be123c',
      activeCls:
        'bg-rose-500/20 border-rose-500 text-rose-200 shadow-[0_0_12px_rgba(244,63,94,0.24)]',
    },
    {
      id: 'inter' as const,
      code: 'IM',
      label: 'Inter',
      ring: '#10b981',
      ringOutline: '#047857',
      activeCls:
        'bg-emerald-500/20 border-emerald-400 text-emerald-200 shadow-[0_0_12px_rgba(16,185,129,0.24)]',
    },
    {
      id: 'wet' as const,
      code: 'W',
      label: 'Wet',
      ring: '#38bdf8',
      ringOutline: '#0369a1',
      activeCls:
        'bg-sky-500/20 border-sky-400 text-sky-200 shadow-[0_0_12px_rgba(56,189,248,0.24)]',
    },
    {
      id: 'auto' as const,
      code: 'AUTO',
      label: tr('Sim / Auto', 'Sim / Auto'),
      ring: '#22d3ee',
      ringOutline: '#0e7490',
      activeCls:
        'bg-cyan-500/15 border-cyan-400 text-cyan-200 shadow-[0_0_12px_rgba(34,211,238,0.2)]',
    },
  ]

  return (
    <div className={`grid gap-2 ${gridClassName}`}>
      {options.map((opt) => {
        const isActive = value === opt.id || (value === 'slick' && opt.id === 'medium')
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => onChange(opt.id)}
            className={`flex items-center gap-2 px-2.5 py-2 min-h-[52px] rounded-lg border-2 text-left transition active:scale-[0.98] ${
              isActive
                ? opt.activeCls
                : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
            }`}
          >
            {opt.id === 'auto' ? (
              <span
                className="w-7 h-7 rounded-full border-2 border-dashed border-cyan-400 text-cyan-300 flex items-center justify-center text-xs font-extrabold shrink-0"
                aria-hidden="true"
              >
                A
              </span>
            ) : (
              <span
                className="w-7 h-7 rounded-full flex items-center justify-center shrink-0"
                style={{
                  backgroundColor: '#111827',
                  border: `3.5px solid ${opt.ring}`,
                  boxShadow: `0 0 0 1px ${opt.ringOutline}`,
                }}
                aria-hidden="true"
              >
                <span className="w-2 h-2 rounded-full bg-slate-500" />
              </span>
            )}
            <span className="min-w-0 leading-tight">
              <span className="block text-sm font-extrabold font-mono tracking-tight">{opt.code}</span>
              <span className="block text-[11px] opacity-85 truncate">{opt.label}</span>
            </span>
            {isActive && (
              <span className="ml-auto text-xs font-extrabold shrink-0" aria-hidden="true">
                ✓
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
