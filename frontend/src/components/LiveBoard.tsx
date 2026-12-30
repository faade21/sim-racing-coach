import React, { useEffect, useState } from 'react'
import { Activity, ChevronDown, ChevronUp, Gauge, Radio } from 'lucide-react'
import { formatLapTime, getAuthToken } from '../api'
import { useI18n } from '../i18n'
import type { LiveTelemetrySnapshot } from '../types'

interface Props {
  collapsed: boolean
  onToggleCollapse: () => void
  onWheelEvent?: (eventId: number, kind: string, message: string, radioMuted: boolean) => void
}

export const LiveBoard: React.FC<Props> = ({ collapsed, onToggleCollapse, onWheelEvent }) => {
  const { tr } = useI18n()
  const [snap, setSnap] = useState<LiveTelemetrySnapshot | null>(null)
  const onWheelEventRef = React.useRef(onWheelEvent)
  onWheelEventRef.current = onWheelEvent

  useEffect(() => {
    let ws: WebSocket | null = null
    let closed = false
    let retryTimer: number | null = null

    const connect = () => {
      if (closed) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const token = getAuthToken()
      const qs = token ? `?token=${encodeURIComponent(token)}` : ''
      ws = new WebSocket(`${proto}//${window.location.host}/api/ws/live${qs}`)
      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as LiveTelemetrySnapshot
          setSnap(parsed)
          if (parsed.wheel_event_id && onWheelEventRef.current) {
            onWheelEventRef.current(
              parsed.wheel_event_id,
              parsed.wheel_event_kind || '',
              parsed.wheel_event_message || '',
              Boolean(parsed.radio_muted_by_wheel)
            )
          }
        } catch {
          // ignore malformed frame
        }
      }
      ws.onclose = () => {
        if (!closed) {
          retryTimer = window.setTimeout(connect, 2000)
        }
      }
      ws.onerror = () => {
        ws?.close()
      }
    }

    connect()
    return () => {
      closed = true
      if (retryTimer !== null) window.clearTimeout(retryTimer)
      ws?.close()
    }
  }, [])

  const connected = Boolean(snap?.simhub_connected)
  const rpmPct = snap && snap.max_rpm > 0 ? Math.min(100, Math.round((snap.rpms / snap.max_rpm) * 100)) : 0

  return (
    <div className="bg-carbon-900 border border-carbon-700 rounded-lg px-3 py-2">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={onToggleCollapse}
          className="flex items-center gap-2 min-w-0 text-left group"
        >
          <span
            className={`w-2 h-2 rounded-full shrink-0 ${
              connected ? 'bg-emerald-400 animate-pulse shadow-[0_0_8px_#34d399]' : 'bg-slate-600'
            }`}
          />
          <span className="text-xs font-bold text-slate-100 group-hover:text-cyan-300 flex items-center gap-1.5 transition shrink-0">
            <Gauge className="w-3.5 h-3.5 text-cyan-400" />
            {tr('Live-Telemetrie', 'Live Telemetry')}
          </span>
          {connected && snap ? (
            <span className="text-[11px] font-mono tabular-nums text-slate-300 truncate">
              {snap.speed_kmh.toFixed(0)} km/h • G{snap.gear || 'N'} • {snap.game} ({snap.packets_per_sec} Hz)
            </span>
          ) : (
            <span className="text-[11px] text-slate-500 truncate">Standby (Port 20777)</span>
          )}
        </button>

        <div className="flex items-center gap-2 shrink-0">
          {!collapsed && connected && snap && (
            <span className="text-[10px] text-slate-500 hidden md:inline">
              {tr(
                `Runde #${snap.current_lap} • Boxenfunk erst nach Zieldurchfahrt`,
                `Lap #${snap.current_lap} • Pit radio after crossing finish line`
              )}
            </span>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            title={
              collapsed
                ? tr('Live-Board aufklappen', 'Expand live board')
                : tr('Live-Board einklappen', 'Collapse live board')
            }
            className="p-0.5 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
          >
            {collapsed ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {!collapsed && (
      <div className="mt-2">
      {!connected || !snap ? (
        <div className="py-3 px-4 rounded bg-carbon-950/70 border border-carbon-800 flex items-center justify-between text-xs text-slate-400">
          <span className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-slate-500" />
            {tr(
              'Sobald du im Simulator auf der Strecke bist (oder ein SimHub-Replay startest), erscheinen hier live Speed, Pedale, Gang, Rundenzeit & Reifentemperaturen.',
              'As soon as you are on track in the simulator (or play a SimHub replay), live speed, pedals, gear, lap time & tyre temperatures will appear here.'
            )}
          </span>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-center">
          {/* Speed + Gear + RPM */}
          <div className="lg:col-span-3 bg-carbon-950 border border-carbon-800 rounded-lg p-2.5 flex items-center justify-between">
            <div>
              <div className="text-[10px] uppercase text-slate-500">Speed</div>
              <div className="text-2xl font-bold font-mono tabular-nums text-cyan-300 leading-none">
                {snap.speed_kmh.toFixed(0)}
                <span className="text-xs text-slate-400 font-normal ml-1">km/h</span>
              </div>
              <div className="mt-2 w-28 h-1.5 bg-carbon-800 rounded overflow-hidden">
                <div
                  className={`h-full transition-all duration-75 ${
                    rpmPct > 92 ? 'bg-rose-500' : rpmPct > 80 ? 'bg-amber-400' : 'bg-cyan-400'
                  }`}
                  style={{ width: `${rpmPct}%` }}
                />
              </div>
            </div>
            <div className="w-12 h-12 rounded-lg bg-carbon-800 border border-carbon-600 flex flex-col items-center justify-center">
              <span className="text-[9px] text-slate-400">{tr('GANG', 'GEAR')}</span>
              <span className="text-xl font-black font-mono text-amber-300 leading-none">
                {snap.gear || 'N'}
              </span>
            </div>
          </div>

          {/* Live Pedals + ABS/TC */}
          <div className="lg:col-span-4 bg-carbon-950 border border-carbon-800 rounded-lg p-2.5 space-y-2">
            <div>
              <div className="flex justify-between text-[10px] font-mono tabular-nums mb-0.5">
                <span className="text-emerald-400">{tr('GAS', 'THROTTLE')}</span>
                <span>{snap.throttle.toFixed(0)}%</span>
              </div>
              <div className="w-full h-2.5 bg-carbon-800 rounded overflow-hidden">
                <div
                  className="h-full bg-emerald-500 transition-all duration-75"
                  style={{ width: `${Math.min(100, Math.max(0, snap.throttle))}%` }}
                />
              </div>
            </div>
            <div>
              <div className="flex justify-between text-[10px] font-mono tabular-nums mb-0.5">
                <span className="text-rose-400">{tr('BREMSE', 'BRAKE')}</span>
                <span>{snap.brake.toFixed(0)}%</span>
              </div>
              <div className="w-full h-2.5 bg-carbon-800 rounded overflow-hidden">
                <div
                  className="h-full bg-rose-500 transition-all duration-75"
                  style={{ width: `${Math.min(100, Math.max(0, snap.brake))}%` }}
                />
              </div>
            </div>
            <div className="flex items-center justify-between text-[10px] pt-0.5">
              <div className="flex gap-1.5">
                <span
                  className={`px-1.5 py-0.5 rounded font-bold ${
                    snap.abs_active
                      ? 'bg-rose-500 text-white'
                      : 'bg-carbon-800 text-slate-600'
                  }`}
                >
                  ABS
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded font-bold ${
                    snap.tc_active
                      ? 'bg-violet-500 text-white'
                      : 'bg-carbon-800 text-slate-600'
                  }`}
                >
                  TC
                </span>
              </div>
              <span className="font-mono tabular-nums text-slate-400">
                {tr('Lenkung', 'Steering')}: {snap.steer_deg.toFixed(0)}°
              </span>
            </div>
          </div>

          {/* Lap Time + Track Progress */}
          <div className="lg:col-span-3 bg-carbon-950 border border-carbon-800 rounded-lg p-2.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] uppercase text-slate-500">
                {tr(`Aktuelle Runde #${snap.current_lap}`, `Current Lap #${snap.current_lap}`)}
              </span>
              <span className="font-mono tabular-nums text-xs font-bold text-slate-100">
                {formatLapTime(snap.current_lap_time_s)}
              </span>
            </div>
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-slate-500">{tr('Letzte Runde', 'Last Lap')}</span>
              <span className="font-mono tabular-nums text-amber-300">
                {formatLapTime(snap.last_lap_time_s)}
              </span>
            </div>
            <div>
              <div className="flex justify-between text-[10px] text-slate-500 mb-0.5">
                <span>{tr('Streckenfortschritt', 'Track Progress')}</span>
                <span className="font-mono tabular-nums">{snap.track_pos_pct.toFixed(1)}%</span>
              </div>
              <div className="w-full h-1.5 bg-carbon-800 rounded overflow-hidden">
                <div
                  className="h-full bg-cyan-400 transition-all duration-100"
                  style={{ width: `${Math.min(100, Math.max(0, snap.track_pos_pct))}%` }}
                />
              </div>
            </div>
          </div>

          {/* Live Tyres */}
          <div className="lg:col-span-2 bg-carbon-950 border border-carbon-800 rounded-lg p-2 grid grid-cols-2 gap-1 text-[11px] font-mono tabular-nums">
            {[
              ['FL', snap.tyre_temp_fl],
              ['FR', snap.tyre_temp_fr],
              ['RL', snap.tyre_temp_rl],
              ['RR', snap.tyre_temp_rr],
            ].map(([lbl, val]) => (
              <div key={String(lbl)} className="px-1.5 py-1 rounded bg-carbon-900 flex justify-between">
                <span className="text-slate-500">{lbl}</span>
                <span className="text-slate-200">{Number(val) > 0 ? `${Number(val).toFixed(0)}°` : '—'}</span>
              </div>
            ))}
          </div>

          {snap.last_radio_script && (
            <div className="lg:col-span-12 px-3 py-1.5 rounded bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-center gap-2">
              <Radio className="w-3.5 h-3.5 shrink-0 text-amber-400" />
              <span className="truncate">
                {tr(`Letzter Boxenfunk: „${snap.last_radio_script}“`, `Last pit radio: "${snap.last_radio_script}"`)}
              </span>
            </div>
          )}
        </div>
      )}
      </div>
      )}
    </div>
  )
}
