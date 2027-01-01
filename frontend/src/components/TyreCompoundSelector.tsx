import React from 'react'
import { Check } from 'lucide-react'
import { useI18n } from '../i18n'
import type { PlayableTyreCompound, RaceConfig } from '../types'

export type TyreCompoundKey = NonNullable<RaceConfig['tyre_compound_override']>

interface Props {
  value: TyreCompoundKey
  onChange: (next: TyreCompoundKey) => void
  allowedCompounds?: PlayableTyreCompound[]
  onToggleAllowed?: (compound: PlayableTyreCompound) => void
  gridClassName?: string
  size?: 'default' | 'large' | 'tile'
  ackFlash?: { compound: TyreCompoundKey; seq: number } | null
}

export const TyreCompoundSelector: React.FC<Props> = ({
  value,
  onChange,
  allowedCompounds,
  onToggleAllowed,
  gridClassName = 'grid-cols-2 sm:grid-cols-3',
  size = 'default',
  ackFlash = null,
}) => {
  const { tr } = useI18n()
  const isLarge = size === 'large'
  const isTile = size === 'tile'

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
    <div className={`grid gap-2 ${gridClassName} ${isLarge || isTile ? 'h-full' : ''}`}>
      {options.map((opt) => {
        const isPlayable = opt.id !== 'auto'
        const isAllowed = !isPlayable || !allowedCompounds || allowedCompounds.includes(opt.id)
        const isLastAllowed =
          isPlayable && isAllowed && allowedCompounds !== undefined && allowedCompounds.length <= 1
        const isActive = isAllowed && (value === opt.id || (value === 'slick' && opt.id === 'medium'))
        const showCheckbox = isPlayable && Boolean(onToggleAllowed)
        const isFlashing = Boolean(ackFlash && ackFlash.compound === opt.id)

        return (
          <div key={opt.id} className={isLarge || isTile ? 'relative h-full' : 'relative'}>
            <button
              key={isFlashing ? `${opt.id}-ack-${ackFlash?.seq}` : opt.id}
              type="button"
              disabled={!isAllowed}
              onClick={() => onChange(opt.id)}
              style={
                isFlashing
                  ? ({
                      '--ack-flash-color': opt.ring,
                      '--ack-flash-glow': `${opt.ring}88`,
                    } as React.CSSProperties)
                  : undefined
              }
              title={
                !isAllowed
                  ? tr('Im Preflight für dieses Rennen gesperrt', 'Locked for this race in Preflight')
                  : undefined
              }
              className={`w-full relative flex transition ${
                isTile
                  ? 'h-full min-h-0 flex-col items-center justify-center text-center gap-1 px-1.5 py-2 rounded-2xl border-2 overflow-hidden'
                  : isLarge
                    ? 'h-full min-h-[64px] items-center gap-2.5 px-3 py-2.5 rounded-xl border-2 text-left'
                    : 'items-center gap-2 px-2.5 py-2 min-h-[52px] rounded-lg border-2 text-left'
              } ${
                showCheckbox ? 'pr-8' : ''
              } ${
                !isAllowed
                  ? 'opacity-45 bg-carbon-950 border-carbon-800 text-slate-500 cursor-not-allowed'
                  : isActive
                    ? `${opt.activeCls} active:scale-[0.98]`
                    : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70 active:scale-[0.98]'
              } ${isFlashing ? 'animate-button-ack' : ''}`}
            >
              {opt.id === 'auto' ? (
                <span
                  className={`${
                    isTile
                      ? 'w-11 h-11 sm:w-12 sm:h-12 text-base'
                      : isLarge
                        ? 'w-9 h-9 sm:w-10 sm:h-10 text-sm'
                        : 'w-7 h-7 text-xs'
                  } rounded-full border-2 border-dashed border-cyan-400 text-cyan-300 flex items-center justify-center font-extrabold shrink-0`}
                  aria-hidden="true"
                >
                  A
                </span>
              ) : (
                <span
                  className={`${
                    isTile
                      ? 'w-11 h-11 sm:w-12 sm:h-12'
                      : isLarge
                        ? 'w-9 h-9 sm:w-10 sm:h-10'
                        : 'w-7 h-7'
                  } rounded-full flex items-center justify-center shrink-0`}
                  style={{
                    backgroundColor: '#111827',
                    border: `${isTile ? '5px' : isLarge ? '4.5px' : '3.5px'} solid ${opt.ring}`,
                    boxShadow: `0 0 0 1px ${opt.ringOutline}`,
                  }}
                  aria-hidden="true"
                >
                  <span
                    className={`${isTile ? 'w-3 h-3' : isLarge ? 'w-2.5 h-2.5' : 'w-2 h-2'} rounded-full bg-slate-500`}
                  />
                </span>
              )}
              <span className="min-w-0 leading-tight">
                <span
                  className={`block font-mono tracking-tight ${
                    isTile
                      ? 'text-base sm:text-lg font-black'
                      : isLarge
                        ? 'text-base sm:text-lg font-black'
                        : 'text-sm font-extrabold'
                  } ${
                    !isAllowed ? 'line-through' : ''
                  }`}
                >
                  {opt.code}
                </span>
                <span className={`block opacity-85 truncate ${isTile ? 'text-[11px] sm:text-xs' : isLarge ? 'text-xs' : 'text-[11px]'}`}>
                  {!isAllowed ? tr('Gesperrt', 'Locked') : opt.label}
                </span>
              </span>
              {isActive && !showCheckbox && (
                <span
                  className={
                    isTile
                      ? 'absolute top-1.5 right-2 text-xs sm:text-sm font-extrabold'
                      : `ml-auto font-extrabold shrink-0 ${isLarge ? 'text-sm' : 'text-xs'}`
                  }
                  aria-hidden="true"
                >
                  ✓
                </span>
              )}
              {isActive && showCheckbox && (
                <span
                  className="ml-auto self-end text-[11px] font-extrabold leading-none shrink-0"
                  aria-hidden="true"
                >
                  ✓
                </span>
              )}
            </button>

            {showCheckbox && (
              <button
                type="button"
                role="checkbox"
                aria-checked={isAllowed}
                aria-label={
                  isAllowed
                    ? tr(`${opt.code} sperren`, `Lock ${opt.code}`)
                    : tr(`${opt.code} freigeben`, `Allow ${opt.code}`)
                }
                disabled={isLastAllowed}
                onClick={(e) => {
                  e.stopPropagation()
                  onToggleAllowed?.(opt.id)
                }}
                title={
                  isLastAllowed
                    ? tr('Mindestens ein Reifen muss erlaubt bleiben', 'At least one tyre must stay allowed')
                    : isAllowed
                      ? tr('Erlaubt — klicken zum Sperren', 'Allowed — click to lock')
                      : tr('Gesperrt — klicken zum Freigeben', 'Locked — click to allow')
                }
                className={`absolute top-1.5 right-1.5 z-10 w-5 h-5 rounded border flex items-center justify-center transition ${
                  isAllowed
                    ? 'bg-cyan-500/25 border-cyan-400 text-cyan-200 hover:bg-cyan-500/35'
                    : 'bg-carbon-950 border-carbon-600 text-transparent hover:border-slate-400'
                } ${isLastAllowed ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer'}`}
              >
                <Check className="w-3.5 h-3.5 stroke-[3]" />
              </button>
            )}
          </div>
        )
      })}
    </div>
  )
}
