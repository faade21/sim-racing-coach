import React, { useEffect, useRef, useState } from 'react'
import * as echarts from 'echarts'
import { ChevronDown, ChevronUp, RotateCcw, ZoomIn } from 'lucide-react'
import { useI18n } from '../i18n'
import type { CornerAnalysis, StraightAnalysis, TraceSeries } from '../types'

interface Props {
  traces: TraceSeries
  selectedCorner: CornerAnalysis | null
  selectedStraight?: StraightAnalysis | null
  lapLabel: string
  refLabel: string
  collapsed: boolean
  onToggleCollapse: () => void
  onHoverDist: (distM: number | null) => void
}

export const TelemetryCharts: React.FC<Props> = ({
  traces,
  selectedCorner,
  selectedStraight = null,
  lapLabel,
  refLabel,
  collapsed,
  onToggleCollapse,
  onHoverDist,
}) => {
  const { isDe, tr } = useI18n()
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)
  const onHoverRef = useRef(onHoverDist)
  const maxDistRef = useRef(1000)
  const rafHoverRef = useRef<number | null>(null)
  const zoomTimerRef = useRef<number | null>(null)

  const [zoomRangeM, setZoomRangeM] = useState<[number, number] | null>(null)

  useEffect(() => {
    onHoverRef.current = onHoverDist
  }, [onHoverDist])

  // Initialize ONE single ECharts instance with 4 stacked grids (native zero-loop zoom sync!)
  useEffect(() => {
    if (!containerRef.current) return
    const chart = echarts.init(containerRef.current, undefined, { renderer: 'canvas' })
    chartRef.current = chart

    // Sync hover distance to 2D Track Map via rAF (no React thrashing)
    chart.on('updateAxisPointer', (evt: unknown) => {
      const e = evt as { axesInfo?: Array<{ value?: number }> }
      const val = e.axesInfo?.[0]?.value
      if (typeof val !== 'number' || !Number.isFinite(val)) return
      if (rafHoverRef.current !== null) return
      rafHoverRef.current = window.requestAnimationFrame(() => {
        rafHoverRef.current = null
        onHoverRef.current(val)
      })
    })

    // Debounced read-only indicator of current zoom range (never dispatches back into ECharts!)
    chart.on('datazoom', () => {
      if (zoomTimerRef.current !== null) {
        window.clearTimeout(zoomTimerRef.current)
      }
      zoomTimerRef.current = window.setTimeout(() => {
        zoomTimerRef.current = null
        const inst = chartRef.current
        if (!inst) return
        const opt = inst.getOption() as {
          dataZoom?: Array<{ start?: number; end?: number }>
        }
        const dz = opt.dataZoom?.[0]
        const startPct = typeof dz?.start === 'number' ? dz.start : 0
        const endPct = typeof dz?.end === 'number' ? dz.end : 100
        const maxD = maxDistRef.current
        if (startPct > 0.5 || endPct < 99.5) {
          setZoomRangeM([Math.round((startPct / 100) * maxD), Math.round((endPct / 100) * maxD)])
        } else {
          setZoomRangeM(null)
        }
      }, 80)
    })

    const onResize = () => chart.resize()
    window.addEventListener('resize', onResize)

    // Automatically resize canvas when left/right sidebars slide in or out
    const ro = new ResizeObserver(() => {
      chart.resize()
    })
    ro.observe(containerRef.current)

    return () => {
      window.removeEventListener('resize', onResize)
      ro.disconnect()
      if (rafHoverRef.current !== null) window.cancelAnimationFrame(rafHoverRef.current)
      if (zoomTimerRef.current !== null) window.clearTimeout(zoomTimerRef.current)
      chart.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    if (!collapsed && chartRef.current) {
      const t = window.setTimeout(() => chartRef.current?.resize(), 50)
      return () => window.clearTimeout(t)
    }
  }, [collapsed])

  const resetZoom = () => {
    const chart = chartRef.current
    if (!chart) return
    chart.dispatchAction({
      type: 'dataZoom',
      dataZoomIndex: 0,
      start: 0,
      end: 100,
    })
    setZoomRangeM(null)
  }

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return

    const dist = traces.dist_m
    const maxDist = dist.length ? dist[dist.length - 1] : 1000
    maxDistRef.current = maxDist
    const showRpm = Boolean(traces.has_rpm && traces.lap_rpm && traces.lap_rpm.length === dist.length)

    const activeSpan = selectedCorner
      ? { start: Math.max(0, selectedCorner.start_m - 45), end: Math.min(maxDist, selectedCorner.end_m + 65), hiStart: selectedCorner.start_m, hiEnd: selectedCorner.end_m }
      : selectedStraight
        ? { start: Math.max(0, selectedStraight.start_m - 30), end: Math.min(maxDist, selectedStraight.end_m + 30), hiStart: selectedStraight.start_m, hiEnd: selectedStraight.end_m }
        : null

    const startVal = activeSpan ? activeSpan.start : 0
    const endVal = activeSpan ? activeSpan.end : maxDist
    const startPct = (startVal / Math.max(maxDist, 1)) * 100
    const endPct = (endVal / Math.max(maxDist, 1)) * 100

    setZoomRangeM(activeSpan ? [Math.round(startVal), Math.round(endVal)] : null)

    const pair = (ys: number[]) => dist.map((d, i) => [d, ys[i]])

    const absPts = dist
      .map((d, i) => (traces.lap_abs[i] > 0 ? [d, 103] : null))
      .filter((p): p is number[] => p !== null)
    const tcPts = dist
      .map((d, i) => (traces.lap_tc[i] > 0 ? [d, 96] : null))
      .filter((p): p is number[] => p !== null)

    const cornerMarkArea = activeSpan
      ? {
          silent: true,
          itemStyle: { color: 'rgba(34, 211, 238, 0.10)' },
          data: [[{ xAxis: activeSpan.hiStart }, { xAxis: activeSpan.hiEnd }]] as [
            [{ xAxis: number }, { xAxis: number }],
          ],
        }
      : undefined

    const makeXAxis = (gridIndex: number, showLabels: boolean) => ({
      type: 'value' as const,
      gridIndex,
      min: 0,
      max: maxDist,
      axisLine: { lineStyle: { color: '#27354d' } },
      axisTick: { show: showLabels },
      axisLabel: showLabels
        ? { color: '#94a3b8', fontSize: 10, formatter: '{value} m' }
        : { show: false },
      splitLine: { lineStyle: { color: '#161f2e' } },
    })

    const option: echarts.EChartsOption = {
      animation: false,
      backgroundColor: 'transparent',
      axisPointer: {
        link: [{ xAxisIndex: 'all' }],
        lineStyle: { color: '#22d3ee', width: 1, type: 'dashed' },
      },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(13, 17, 25, 0.95)',
        borderColor: '#27354d',
        textStyle: { color: '#e2e8f0', fontSize: 11 },
        axisPointer: { type: 'line' },
      },
      title: [
        {
          text: isDe
            ? 'Zeit-Delta (Δt in s — positiv = Zeitverlust)'
            : 'Time Delta (Δt in s — positive = time loss)',
          left: 56,
          top: 6,
          textStyle: { color: '#94a3b8', fontSize: 11, fontWeight: 600 },
        },
        {
          text: isDe
            ? `Geschwindigkeit (km/h)  —  Cyan: ${lapLabel}  |  Gelb gestrichelt: ${refLabel}`
            : `Speed (km/h)  —  Cyan: ${lapLabel}  |  Amber dashed: ${refLabel}`,
          left: 56,
          top: 158,
          textStyle: { color: '#94a3b8', fontSize: 11, fontWeight: 600 },
        },
        {
          text: isDe
            ? 'Pedale — Gas (Grün) & Bremse (Rot) (%)  •  Punkte: ABS / TC'
            : 'Pedals — Throttle (Green) & Brake (Red) (%)  •  Dots: ABS / TC',
          left: 56,
          top: 336,
          textStyle: { color: '#94a3b8', fontSize: 11, fontWeight: 600 },
        },
        {
          text: traces.has_steering
            ? isDe
              ? 'Gang (Blau / Ref gestrichelt) & Lenkwinkel ° (Violett)'
              : 'Gear (Blue / Ref dashed) & Steering Angle ° (Violet)'
            : isDe
              ? 'Gang (Blau / Ref gestrichelt)'
              : 'Gear (Blue / Ref dashed)',
          left: 56,
          top: 514,
          textStyle: { color: '#94a3b8', fontSize: 11, fontWeight: 600 },
        },
        ...(showRpm
          ? [
              {
                text: isDe
                  ? `Drehzahl (RPM)  —  Cyan: ${lapLabel}  |  Gelb gestrichelt: ${refLabel}`
                  : `Engine RPM  —  Cyan: ${lapLabel}  |  Amber dashed: ${refLabel}`,
                left: 56,
                top: 678,
                textStyle: { color: '#94a3b8', fontSize: 11, fontWeight: 600 },
              },
            ]
          : []),
      ],
      grid: [
        { left: 56, right: 48, top: 26, height: 112 },
        { left: 56, right: 48, top: 180, height: 136 },
        { left: 56, right: 48, top: 358, height: 136 },
        { left: 56, right: 48, top: 536, height: 122 },
        ...(showRpm ? [{ left: 56, right: 48, top: 700, height: 118 }] : []),
      ],
      xAxis: [
        makeXAxis(0, false),
        makeXAxis(1, false),
        makeXAxis(2, false),
        makeXAxis(3, !showRpm),
        ...(showRpm ? [makeXAxis(4, true)] : []),
      ],
      yAxis: [
        // 0: Delta
        {
          type: 'value',
          gridIndex: 0,
          axisLabel: {
            color: '#94a3b8',
            fontSize: 10,
            formatter: (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(2)}s`,
          },
          splitLine: { lineStyle: { color: '#161f2e' } },
        },
        // 1: Speed
        {
          type: 'value',
          gridIndex: 1,
          axisLabel: { color: '#94a3b8', fontSize: 10 },
          splitLine: { lineStyle: { color: '#161f2e' } },
        },
        // 2: Pedals
        {
          type: 'value',
          gridIndex: 2,
          min: 0,
          max: 108,
          axisLabel: { color: '#94a3b8', fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: '#161f2e' } },
        },
        // 3: Gear (left)
        {
          type: 'value',
          gridIndex: 3,
          min: 1,
          max: 7,
          axisLabel: { color: '#38bdf8', fontSize: 10 },
          splitLine: { lineStyle: { color: '#161f2e' } },
        },
        // 4: Steering (right)
        {
          type: 'value',
          gridIndex: 3,
          position: 'right',
          axisLabel: { color: '#a78bfa', fontSize: 10, formatter: '{value}°' },
          splitLine: { show: false },
        },
        ...(showRpm
          ? [
              // 5: RPM
              {
                type: 'value' as const,
                gridIndex: 4,
                scale: true,
                axisLabel: {
                  color: '#94a3b8',
                  fontSize: 10,
                  formatter: (v: number) => `${(v / 1000).toFixed(1)}k`,
                },
                splitLine: { lineStyle: { color: '#161f2e' } },
              },
            ]
          : []),
      ],
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: showRpm ? [0, 1, 2, 3, 4] : [0, 1, 2, 3],
          start: startPct,
          end: endPct,
          filterMode: 'none',
          zoomOnMouseWheel: true,
          moveOnMouseMove: true,
        },
        {
          type: 'slider',
          xAxisIndex: showRpm ? [0, 1, 2, 3, 4] : [0, 1, 2, 3],
          height: 24,
          bottom: 10,
          left: 56,
          right: 48,
          start: startPct,
          end: endPct,
          filterMode: 'none',
          borderColor: '#27354d',
          backgroundColor: '#080b10',
          fillerColor: 'rgba(34, 211, 238, 0.20)',
          handleStyle: { color: '#22d3ee', borderColor: '#080b10' },
          moveHandleStyle: { color: '#38bdf8' },
          textStyle: { color: '#94a3b8', fontSize: 10 },
          labelFormatter: (val: number) => `${Math.round(val)} m`,
        },
      ],
      series: [
        // Grid 0: Delta
        {
          name: 'Delta (s)',
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          showSymbol: false,
          lineStyle: { width: 2, color: '#f43f5e' },
          areaStyle: { color: 'rgba(244, 63, 94, 0.14)' },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: '#475569', type: 'dashed' },
            data: [{ yAxis: 0 }],
          },
          markArea: cornerMarkArea,
          data: pair(traces.delta_s),
        },
        // Grid 1: Speed
        {
          name: `Speed (${lapLabel})`,
          type: 'line',
          xAxisIndex: 1,
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 2, color: '#22d3ee' },
          markArea: cornerMarkArea,
          data: pair(traces.lap_speed),
        },
        {
          name: `Speed (${refLabel})`,
          type: 'line',
          xAxisIndex: 1,
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 1.5, color: '#f59e0b', type: 'dashed' },
          data: pair(traces.ref_speed),
        },
        // Grid 2: Throttle, Brake, ABS, TC
        {
          name: isDe ? 'Gas (%)' : 'Throttle (%)',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#10b981' },
          markArea: cornerMarkArea,
          data: pair(traces.lap_throttle),
        },
        {
          name: isDe ? 'Gas Ref (%)' : 'Throttle Ref (%)',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          showSymbol: false,
          lineStyle: { width: 1.2, color: '#10b981', type: 'dashed', opacity: 0.45 },
          data: pair(traces.ref_throttle),
        },
        {
          name: isDe ? 'Bremse (%)' : 'Brake (%)',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#ef4444' },
          areaStyle: { color: 'rgba(239, 68, 68, 0.10)' },
          data: pair(traces.lap_brake),
        },
        {
          name: isDe ? 'Bremse Ref (%)' : 'Brake Ref (%)',
          type: 'line',
          xAxisIndex: 2,
          yAxisIndex: 2,
          showSymbol: false,
          lineStyle: { width: 1.2, color: '#f59e0b', type: 'dashed', opacity: 0.55 },
          data: pair(traces.ref_brake),
        },
        {
          name: 'ABS',
          type: 'scatter',
          xAxisIndex: 2,
          yAxisIndex: 2,
          symbolSize: 5,
          itemStyle: { color: '#fb7185' },
          data: absPts,
        },
        {
          name: 'TC',
          type: 'scatter',
          xAxisIndex: 2,
          yAxisIndex: 2,
          symbolSize: 5,
          itemStyle: { color: '#a78bfa' },
          data: tcPts,
        },
        // Grid 3: Gear & Steering
        {
          name: isDe ? 'Gang' : 'Gear',
          type: 'line',
          step: 'end',
          xAxisIndex: 3,
          yAxisIndex: 3,
          showSymbol: false,
          lineStyle: { width: 1.8, color: '#38bdf8' },
          markArea: cornerMarkArea,
          data: pair(traces.lap_gear),
        },
        {
          name: isDe ? 'Gang Ref' : 'Gear Ref',
          type: 'line',
          step: 'end',
          xAxisIndex: 3,
          yAxisIndex: 3,
          showSymbol: false,
          lineStyle: { width: 1.2, color: '#f59e0b', type: 'dashed', opacity: 0.6 },
          data: pair(traces.ref_gear),
        },
        ...(traces.has_steering
          ? [
              {
                name: isDe ? 'Lenkung (°)' : 'Steering (°)',
                type: 'line' as const,
                xAxisIndex: 3,
                yAxisIndex: 4,
                showSymbol: false,
                lineStyle: { width: 1.6, color: '#a78bfa' },
                data: pair(traces.lap_steer),
              },
              {
                name: isDe ? 'Lenkung Ref (°)' : 'Steering Ref (°)',
                type: 'line' as const,
                xAxisIndex: 3,
                yAxisIndex: 4,
                showSymbol: false,
                lineStyle: { width: 1.1, color: '#f59e0b', type: 'dashed' as const, opacity: 0.45 },
                data: pair(traces.ref_steer),
              },
            ]
          : []),
        ...(showRpm && traces.lap_rpm && traces.ref_rpm
          ? [
              {
                name: `RPM (${lapLabel})`,
                type: 'line' as const,
                xAxisIndex: 4,
                yAxisIndex: 5,
                showSymbol: false,
                lineStyle: { width: 1.8, color: '#22d3ee' },
                markArea: cornerMarkArea,
                data: pair(traces.lap_rpm),
              },
              {
                name: `RPM (${refLabel})`,
                type: 'line' as const,
                xAxisIndex: 4,
                yAxisIndex: 5,
                showSymbol: false,
                lineStyle: { width: 1.3, color: '#f59e0b', type: 'dashed' as const, opacity: 0.7 },
                data: pair(traces.ref_rpm),
              },
            ]
          : []),
      ],
    }

    chart.setOption(option, true)
    chart.resize()
  }, [traces, selectedCorner, selectedStraight, lapLabel, refLabel, isDe])

  const hasRpmPanel = Boolean(traces.has_rpm && traces.lap_rpm && traces.lap_rpm.length === traces.dist_m.length)

  return (
    <div
      className="bg-carbon-900 border border-carbon-700 rounded-lg p-2"
      onMouseLeave={() => onHoverDist(null)}
    >
      <div className="px-2 py-0.5 flex items-center justify-between text-[11px] text-slate-400">
        <button
          type="button"
          onClick={onToggleCollapse}
          className="inline-flex items-center gap-1.5 text-slate-200 font-semibold hover:text-cyan-300 transition"
        >
          <ZoomIn className="w-3.5 h-3.5 text-cyan-400" />
          <span>{tr('Telemetrie-Graphen', 'Telemetry Charts')}</span>
          <span className="font-normal text-slate-400 hidden sm:inline">
            {tr(
              `(Mausrad, Ziehen oder Schieberegler zoomt alle ${hasRpmPanel ? 5 : 4} Zeitreihen)`,
              `(Scroll wheel, drag, or slider zooms all ${hasRpmPanel ? 5 : 4} channels)`
            )}
          </span>
        </button>
        <div className="flex items-center gap-2">
          {!collapsed && zoomRangeM && (
            <>
              <span className="font-mono tabular-nums text-cyan-300">
                {zoomRangeM[0]} m – {zoomRangeM[1]} m
              </span>
              <button
                onClick={resetZoom}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400 transition"
              >
                <RotateCcw className="w-3 h-3" />
                Reset
              </button>
            </>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            title={
              collapsed
                ? tr('Telemetrie aufklappen', 'Expand telemetry charts')
                : tr('Telemetrie einklappen', 'Collapse telemetry charts')
            }
            className="p-1 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
          >
            {collapsed ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        className="w-full"
        style={{ height: collapsed ? 0 : hasRpmPanel ? 866 : 716, overflow: 'hidden' }}
      />
    </div>
  )
}
