import React, { useMemo } from 'react'
import { useI18n } from '../i18n'
import type { CornerAnalysis, TraceSeries } from '../types'

interface Props {
  traces: TraceSeries
  corners: CornerAnalysis[]
  selectedCornerIndex: number | null
  hoverDistM: number | null
  onSelectCorner: (corner: CornerAnalysis | null) => void
}

export const TrackMap2D: React.FC<Props> = ({
  traces,
  corners,
  selectedCornerIndex,
  hoverDistM,
  onSelectCorner,
}) => {
  const { tr } = useI18n()
  const layout = useMemo(() => {
    const xs = traces.track_x
    const ys = traces.track_y
    if (!xs.length || !ys.length) return null

    const minX = Math.min(...xs)
    const maxX = Math.max(...xs)
    const minY = Math.min(...ys)
    const maxY = Math.max(...ys)
    const spanX = Math.max(maxX - minX, 1)
    const spanY = Math.max(maxY - minY, 1)
    const pad = 28
    const w = 320
    const h = 230
    const scale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY)
    const offX = (w - spanX * scale) / 2
    const offY = (h - spanY * scale) / 2

    const toSvg = (x: number, y: number): [number, number] => [
      offX + (x - minX) * scale,
      h - (offY + (y - minY) * scale),
    ]

    const pts = xs.map((x, i) => toSvg(x, ys[i]))
    const firstPt = pts[0]
    const lastPt = pts[pts.length - 1]
    const closeGapPx = Math.hypot(firstPt[0] - lastPt[0], firstPt[1] - lastPt[1])
    const fullPath =
      pts.map(([px, py], i) => `${i === 0 ? 'M' : 'L'}${px.toFixed(1)},${py.toFixed(1)}`).join(' ') +
      (closeGapPx <= 35 ? ' Z' : '')

    const cornerPaths = corners.map((c) => {
      const segPts: [number, number][] = []
      let apexPt: [number, number] = pts[0]
      let bestApexDiff = Infinity

      for (let i = 0; i < traces.dist_m.length; i++) {
        const d = traces.dist_m[i]
        if (d >= c.start_m && d <= c.end_m) {
          segPts.push(pts[i])
        }
        const diff = Math.abs(d - c.apex_m)
        if (diff < bestApexDiff) {
          bestApexDiff = diff
          apexPt = pts[i]
        }
      }

      const dPath = segPts.map(([px, py], i) => `${i === 0 ? 'M' : 'L'}${px.toFixed(1)},${py.toFixed(1)}`).join(' ')
      const color =
        c.time_loss_s >= 0.18
          ? '#ef4444'
          : c.time_loss_s >= 0.06
            ? '#f59e0b'
            : '#10b981'

      return { corner: c, path: dPath, apexPt, color }
    })

    // Compute crisp driving-direction angle at Start/Finish
    const dirIdx = Math.min(pts.length - 1, Math.max(1, Math.floor(pts.length * 0.02)))
    const dirAngleDeg =
      (Math.atan2(pts[dirIdx][1] - pts[0][1], pts[dirIdx][0] - pts[0][0]) * 180) / Math.PI

    return { w, h, pts, fullPath, cornerPaths, startPt: pts[0], dirAngleDeg }
  }, [traces, corners])

  const hoverPt = useMemo(() => {
    if (!layout || hoverDistM === null) return null
    let bestIdx = 0
    let bestDiff = Infinity
    for (let i = 0; i < traces.dist_m.length; i++) {
      const diff = Math.abs(traces.dist_m[i] - hoverDistM)
      if (diff < bestDiff) {
        bestDiff = diff
        bestIdx = i
      }
    }
    return layout.pts[bestIdx]
  }, [layout, hoverDistM, traces.dist_m])

  if (!layout) {
    return (
      <div className="h-56 flex items-center justify-center text-xs text-slate-500">
        {tr('Keine Koordinaten für 2D-Streckenkarte vorhanden.', 'No coordinates available for 2D track map.')}
      </div>
    )
  }

  return (
    <div className="bg-carbon-950/60 border border-carbon-800 rounded-lg p-2.5 flex flex-col h-full">
      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="text-[11px] font-semibold text-slate-300">{tr('2D-Streckenkarte', '2D Track Map')}</span>
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-rose-500" /> &gt;0.18s
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-amber-400" /> {tr('leicht', 'minor')}
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-emerald-400" /> {tr('gut', 'good')}
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${layout.w} ${layout.h}`}
        className="w-full h-56 select-none cursor-pointer"
        onClick={() => onSelectCorner(null)}
      >
        {/* Track base outline */}
        <path
          d={layout.fullPath}
          fill="none"
          stroke="#27354d"
          strokeWidth={6}
          strokeLinejoin="round"
        />

        {/* Colored corner highlights */}
        {layout.cornerPaths.map(({ corner, path, apexPt, color }) => {
          const isSelected = selectedCornerIndex === corner.corner_index
          return (
            <g
              key={corner.corner_index}
              onClick={(e) => {
                e.stopPropagation()
                onSelectCorner(isSelected ? null : corner)
              }}
              className="cursor-pointer"
            >
              {path && (
                <path
                  d={path}
                  fill="none"
                  stroke={color}
                  strokeWidth={isSelected ? 8 : 5}
                  strokeLinecap="round"
                  opacity={selectedCornerIndex && !isSelected ? 0.45 : 0.95}
                />
              )}
              <circle
                cx={apexPt[0]}
                cy={apexPt[1]}
                r={isSelected ? 9 : 7}
                fill={isSelected ? '#22d3ee' : '#0d1119'}
                stroke={color}
                strokeWidth={2}
              />
              <text
                x={apexPt[0]}
                y={apexPt[1] + 3}
                textAnchor="middle"
                fontSize={8.5}
                fontWeight="bold"
                fill={isSelected ? '#080b10' : '#f8fafc'}
              >
                {corner.corner_index}
              </text>
            </g>
          )
        })}

        {/* Start/Finish directional chevron */}
        <g
          transform={`translate(${layout.startPt[0].toFixed(1)}, ${layout.startPt[1].toFixed(1)}) rotate(${layout.dirAngleDeg.toFixed(1)})`}
        >
          <polygon
            points="7,0 -4,-4.5 -2,0 -4,4.5"
            fill="#ffffff"
            stroke="#080b10"
            strokeWidth={1.2}
          />
        </g>

        {/* Live hover car cursor synced with charts */}
        {hoverPt && (
          <circle
            cx={hoverPt[0]}
            cy={hoverPt[1]}
            r={5.5}
            fill="#22d3ee"
            stroke="#ffffff"
            strokeWidth={2}
          />
        )}
      </svg>
      <p className="text-[10px] text-slate-500 text-center">
        {tr('Kurvennummer anklicken zum Zoomen in die Telemetrie-Graphen', 'Click a corner number to zoom telemetry charts')}
      </p>
    </div>
  )
}
