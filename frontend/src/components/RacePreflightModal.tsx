import React, { useEffect, useMemo, useRef, useState } from 'react'
import { CheckCircle2, CloudRain, Flag, Fuel, Gamepad2, MapPin, Play, Radio, Search, Timer, Wrench, X } from 'lucide-react'
import { api } from '../api'
import { useI18n } from '../i18n'
import type { PlayableTyreCompound, RaceConfig, RaceTrackOption } from '../types'
import { TyreCompoundSelector, type TyreCompoundKey } from './TyreCompoundSelector'

const ALL_TYRES: PlayableTyreCompound[] = ['hard', 'medium', 'soft', 'inter', 'wet']
const TYRE_SHORT: Record<PlayableTyreCompound, string> = {
  hard: 'RH',
  medium: 'RM',
  soft: 'RS',
  inter: 'IM',
  wet: 'W',
}
const TYRE_LONG: Record<PlayableTyreCompound, string> = {
  hard: 'Hard',
  medium: 'Medium',
  soft: 'Soft',
  inter: 'Inter',
  wet: 'Wet',
}
const DRY_FALLBACK: Record<'soft' | 'medium' | 'hard', Array<'soft' | 'medium' | 'hard'>> = {
  soft: ['soft', 'medium', 'hard'],
  medium: ['medium', 'hard', 'soft'],
  hard: ['hard', 'medium', 'soft'],
}

type SimId = 'GranTurismo7' | 'AssettoCorsaCompetizione' | 'IRacing' | 'LeMansUltimate'

interface Props {
  open: boolean
  activeGame: string
  config: RaceConfig
  selectedPlanCode?: string
  simhubConnected: boolean
  radioEnabled: boolean
  onConfirm: (
    selectedGame: SimId,
    patch: Partial<RaceConfig>,
    chosenPlan: { code: string; title: string } | null
  ) => Promise<void>
  onDismiss: () => void
}

const SIM_OPTIONS: Array<{
  id: SimId
  short: string
  hintDe: string
  hintEn: string
}> = [
  {
    id: 'GranTurismo7',
    short: 'GT7',
    hintDe: 'Renndauer & Startreifen manuell',
    hintEn: 'Manual race length & start tyre',
  },
  {
    id: 'AssettoCorsaCompetizione',
    short: 'ACC',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
  {
    id: 'IRacing',
    short: 'iRacing',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
  {
    id: 'LeMansUltimate',
    short: 'LMU',
    hintDe: 'Zeit & Reifen live via SimHub',
    hintEn: 'Time & tyres live via SimHub',
  },
]

function normalizeSimId(raw: string): SimId {
  const s = (raw || '').toLowerCase()
  if (s.includes('competizione') || s === 'acc') return 'AssettoCorsaCompetizione'
  if (s.includes('iracing')) return 'IRacing'
  if (s.includes('lemans') || s.includes('le mans') || s === 'lmu') return 'LeMansUltimate'
  return 'GranTurismo7'
}

export const RacePreflightModal: React.FC<Props> = ({
  open,
  activeGame,
  config,
  selectedPlanCode = '',
  simhubConnected,
  radioEnabled,
  onConfirm,
  onDismiss,
}) => {
  const { tr } = useI18n()
  const wasOpenRef = useRef(false)
  const tyreManuallyPickedRef = useRef(false)

  const [selectedSim, setSelectedSim] = useState<SimId>(() => normalizeSimId(activeGame))
  const [distMode, setDistMode] = useState<'auto' | 'time_min' | 'laps'>(config.distance_override_mode || 'auto')
  const [distValue, setDistValue] = useState<number>(config.distance_override_value || 0)
  const [startTyre, setStartTyre] = useState<TyreCompoundKey>(config.tyre_compound_override || 'auto')
  const [allowedTyres, setAllowedTyres] = useState<PlayableTyreCompound[]>(() =>
    config.allowed_tyre_compounds && config.allowed_tyre_compounds.length > 0
      ? config.allowed_tyre_compounds
      : ALL_TYRES
  )
  const [mandatoryStops, setMandatoryStops] = useState<number>(config.mandatory_pit_stops || 0)
  const [mandatoryTyreChange, setMandatoryTyreChange] = useState<boolean>(Boolean(config.mandatory_tyre_change))
  const [pitLoss, setPitLoss] = useState<number>(config.pit_stop_loss_s ?? 30)
  const [safetyMargin, setSafetyMargin] = useState<number>(config.safety_margin_laps ?? 1.0)
  const [startWeather, setStartWeather] = useState<'dry' | 'wet' | 'heavy_rain'>(() =>
    config.tyre_compound_override === 'wet'
      ? 'heavy_rain'
      : config.tyre_compound_override === 'inter'
        ? 'wet'
        : 'dry'
  )
  const [trackName, setTrackName] = useState<string>(config.preflight_track_name || '')
  const [trackLengthM, setTrackLengthM] = useState<number>(config.preflight_track_length_m || 0)
  const [trackQuery, setTrackQuery] = useState<string>('')
  const [recentTracks, setRecentTracks] = useState<RaceTrackOption[]>([])
  const [catalogTracks, setCatalogTracks] = useState<RaceTrackOption[]>([])
  const [chosenPlanCode, setChosenPlanCode] = useState<string>(selectedPlanCode || '')
  const [saving, setSaving] = useState(false)

  // Initialize form ONLY on closed -> open transition (never overwrite user edits on 1 Hz WebSocket ticks!)
  useEffect(() => {
    if (open && !wasOpenRef.current) {
      const sim = normalizeSimId(activeGame)
      setSelectedSim(sim)
      setDistMode(config.distance_override_mode || 'auto')
      setDistValue(config.distance_override_value || 0)
      setStartTyre(config.tyre_compound_override || 'auto')
      setAllowedTyres(
        config.allowed_tyre_compounds && config.allowed_tyre_compounds.length > 0
          ? config.allowed_tyre_compounds
          : ALL_TYRES
      )
      setMandatoryStops(config.mandatory_pit_stops || 0)
      setMandatoryTyreChange(Boolean(config.mandatory_tyre_change))
      setPitLoss(config.pit_stop_loss_s ?? 30)
      setSafetyMargin(config.safety_margin_laps ?? 1.0)
      setStartWeather(
        config.tyre_compound_override === 'wet'
          ? 'heavy_rain'
          : config.tyre_compound_override === 'inter'
            ? 'wet'
            : 'dry'
      )
      setTrackName(config.preflight_track_name || '')
      setTrackLengthM(config.preflight_track_length_m || 0)
      setTrackQuery('')
      setChosenPlanCode(selectedPlanCode || '')
      tyreManuallyPickedRef.current = false
      api
        .listRaceTracks()
        .then((res) => {
          setRecentTracks(res.recent || [])
          setCatalogTracks(res.gt7_catalog || [])
        })
        .catch(() => {})
    }
    wasOpenRef.current = open
  }, [open, activeGame, config])

  const isGt7 = selectedSim === 'GranTurismo7'

  const filteredCatalog = useMemo(() => {
    const q = trackQuery.trim().toLowerCase()
    if (!q) return []
    return catalogTracks.filter((t) => t.track_name.toLowerCase().includes(q)).slice(0, 8)
  }, [trackQuery, catalogTracks])

  const preflightPlans = useMemo(() => {
    const estLapMin = trackLengthM > 300 ? Math.max(1.0, Math.min(3.2, trackLengthM / 2900)) : 2.0
    const estMin =
      distMode === 'time_min' && distValue > 0
        ? distValue
        : distMode === 'laps' && distValue > 0
          ? distValue * estLapMin
          : 30
    const minFuelStops = estMin >= 110 ? 2 : estMin >= 55 ? 1 : 0
    const stopsEst = Math.max(mandatoryStops, minFuelStops)
    const stintMin = estMin / (stopsEst + 1)
    const earlyMin = Math.max(8, Math.round(estMin * 0.32))
    const midMin = Math.max(10, Math.round(estMin * 0.5))
    const lateMin = Math.max(12, Math.round(estMin * 0.68))

    const pickDry = (pref: 'soft' | 'medium' | 'hard'): PlayableTyreCompound => {
      for (const c of DRY_FALLBACK[pref]) {
        if (allowedTyres.includes(c)) return c
      }
      return allowedTyres[0] || pref
    }
    const pickWet = (pref: 'inter' | 'wet'): PlayableTyreCompound => {
      if (allowedTyres.includes(pref)) return pref
      const other: PlayableTyreCompound = pref === 'inter' ? 'wet' : 'inter'
      if (allowedTyres.includes(other)) return other
      return pickDry('medium')
    }
    const allowedDry = (['soft', 'medium', 'hard'] as const).filter((c) => allowedTyres.includes(c))

    if (startWeather === 'wet' || startWeather === 'heavy_rain') {
      const wetKey = pickWet(startWeather === 'heavy_rain' ? 'wet' : 'inter')
      const sLbl = `${TYRE_LONG[wetKey]} (${TYRE_SHORT[wetKey]})`
      const dryA = pickDry('medium')
      const dryB = pickDry('soft')
      const dryPairA = dryA === dryB ? TYRE_SHORT[dryA] : `${TYRE_SHORT[dryA]} / ${TYRE_SHORT[dryB]}`
      const dryPairC = dryA === dryB ? TYRE_SHORT[dryB] : `${TYRE_SHORT[dryB]} / ${TYRE_SHORT[dryA]}`
      return [
        {
          code: 'Plan A',
          recommended: true,
          startTyre: wetKey as TyreCompoundKey,
          title: tr(`Regen-Start (${sLbl} → Trocken)`, `Wet Start (${sLbl} → Slicks)`),
          window: tr('Bei Crossover (~15% Nässe)', 'At crossover (~15% wet)'),
          stint: `${TYRE_SHORT[wetKey]} → ${dryPairA}`,
        },
        {
          code: 'Plan B',
          recommended: false,
          startTyre: wetKey as TyreCompoundKey,
          title: tr(`Durchgehend Nass (${sLbl})`, `Stay Wet (${sLbl})`),
          window: stopsEst >= 1 ? tr('Rennmitte / Tankfenster', 'Mid-race / fuel window') : tr('Kein Stopp', 'No stop'),
          stint: `${TYRE_SHORT[wetKey]} → ${TYRE_SHORT[wetKey]}`,
        },
        {
          code: 'Plan C',
          recommended: false,
          startTyre: wetKey as TyreCompoundKey,
          title: tr('Früher Risiko-Undercut Slicks', 'Early Slick Undercut'),
          window: tr('Erste trockene Linie', 'First drying line'),
          stint: `${TYRE_SHORT[wetKey]} → ${dryPairC}`,
        },
      ]
    }

    if (allowedDry.length === 1) {
      const onlyC = allowedDry[0]
      const onlyS = TYRE_SHORT[onlyC]
      const onlyL = TYRE_LONG[onlyC]
      return [
        {
          code: 'Plan A',
          recommended: true,
          startTyre: onlyC as TyreCompoundKey,
          title: stopsEst >= 1 ? tr(`Standard auf ${onlyL}`, `Standard on ${onlyL}`) : tr(`${onlyL}-Durchfahrt`, `${onlyL} Non-Stop`),
          window: stopsEst >= 1 ? tr(`Mitte (~Min ${midMin})`, `Mid (~min ${midMin})`) : tr('Kein Stopp', 'No stop'),
          stint: stopsEst >= 2 ? `${onlyS} → ${onlyS} → ${onlyS}` : stopsEst === 1 ? `${onlyS} → ${onlyS}` : onlyS,
        },
        {
          code: 'Plan B',
          recommended: false,
          startTyre: onlyC as TyreCompoundKey,
          title: stopsEst >= 1 ? tr(`Früher Undercut (${onlyS})`, `Early Undercut (${onlyS})`) : tr(`${onlyL} Attacke`, `${onlyL} Attack`),
          window: stopsEst >= 1 ? tr(`Früh (~Min ${earlyMin})`, `Early (~min ${earlyMin})`) : tr('Kein Stopp', 'No stop'),
          stint: stopsEst >= 1 ? `${onlyS} → ${onlyS}` : onlyS,
        },
        {
          code: 'Plan C',
          recommended: false,
          startTyre: onlyC as TyreCompoundKey,
          title: stopsEst >= 1 ? tr(`Langer Overcut / FCY (${onlyS})`, `Long Overcut / FCY (${onlyS})`) : tr(`${onlyL} / Wetter-Flex`, `${onlyL} / Weather Flex`),
          window: stopsEst >= 1 ? tr(`Spät (~Min ${lateMin})`, `Late (~min ${lateMin})`) : tr('FCY / Wetter', 'FCY / weather'),
          stint: stopsEst >= 1 ? `${onlyS} → ${onlyS}` : onlyS,
        },
      ]
    }

    const basePref: 'soft' | 'medium' | 'hard' =
      stintMin <= 22 && pitLoss < 40
        ? 'soft'
        : stintMin > 36 || (stintMin > 30 && pitLoss >= 38)
          ? 'hard'
          : 'medium'
    const autoRec = pickDry(basePref)

    if (autoRec === 'soft') {
      const endA = pickDry('medium')
      const startB = pickDry('medium')
      const endB = pickDry('soft')
      const startC = pickDry('hard')
      return [
        {
          code: 'Plan A',
          recommended: true,
          startTyre: 'soft' as TyreCompoundKey,
          title:
            stopsEst >= 1
              ? tr(`Sprint-Attacke: Soft → ${TYRE_LONG[endA]}`, `Sprint Attack: Soft → ${TYRE_LONG[endA]}`)
              : tr('Soft-Sprint durchfahren', 'Soft Sprint Non-Stop'),
          window: stopsEst >= 1 ? tr(`~Min ${midMin}`, `~min ${midMin}`) : tr('Kein Stopp', 'No stop'),
          stint:
            stopsEst >= 2
              ? `RS → RS → ${TYRE_SHORT[endA]}`
              : stopsEst === 1
                ? `RS → ${TYRE_SHORT[endA]}`
                : 'RS',
        },
        {
          code: 'Plan B',
          recommended: false,
          startTyre: startB as TyreCompoundKey,
          title:
            stopsEst >= 1
              ? tr(`Ausgewogen: ${TYRE_LONG[startB]} → ${TYRE_LONG[endB]}`, `Balanced: ${TYRE_LONG[startB]} → ${TYRE_LONG[endB]}`)
              : tr(`${TYRE_LONG[startB]} konstant`, `Consistent ${TYRE_LONG[startB]}`),
          window: stopsEst >= 1 ? tr(`Spät (~Min ${lateMin})`, `Late (~min ${lateMin})`) : tr('Kein Stopp', 'No stop'),
          stint: stopsEst >= 1 ? `${TYRE_SHORT[startB]} → ${TYRE_SHORT[endB]}` : TYRE_SHORT[startB],
        },
        {
          code: 'Plan C',
          recommended: false,
          startTyre: startC as TyreCompoundKey,
          title: tr('Langer Stint / Wetter-Flex', 'Long Stint / Weather Flex'),
          window: stopsEst >= 1 ? tr('Spät / FCY', 'Late / FCY') : tr('FCY / Wetter', 'FCY / weather'),
          stint: stopsEst >= 1 ? `${TYRE_SHORT[startC]} → ${TYRE_SHORT[endB]}` : TYRE_SHORT[startC],
        },
      ]
    }

    if (autoRec === 'hard') {
      const endA = pickDry('soft')
      const startB = pickDry('medium')
      const startC = pickDry('soft')
      return [
        {
          code: 'Plan A',
          recommended: true,
          startTyre: 'hard' as TyreCompoundKey,
          title:
            stopsEst >= 1
              ? tr(`Langer Overcut: Hard → ${TYRE_LONG[endA]}`, `Long Overcut: Hard → ${TYRE_LONG[endA]}`)
              : tr('Hard-Durchfahrt', 'Hard Non-Stop'),
          window: stopsEst >= 1 ? tr(`Spät (~Min ${lateMin})`, `Late (~min ${lateMin})`) : tr('Kein Stopp', 'No stop'),
          stint: stopsEst >= 1 ? `RH → ${TYRE_SHORT[endA]}` : 'RH',
        },
        {
          code: 'Plan B',
          recommended: false,
          startTyre: startB as TyreCompoundKey,
          title:
            stopsEst >= 1
              ? tr(`Ausgewogen: ${TYRE_LONG[startB]} → ${TYRE_LONG[startB]}`, `Balanced: ${TYRE_LONG[startB]} → ${TYRE_LONG[startB]}`)
              : tr(`${TYRE_LONG[startB]} + Fuel-Save`, `${TYRE_LONG[startB]} + Fuel Save`),
          window: stopsEst >= 1 ? tr(`Mitte (~Min ${midMin})`, `Mid (~min ${midMin})`) : tr('Kein Stopp', 'No stop'),
          stint: stopsEst >= 1 ? `${TYRE_SHORT[startB]} → ${TYRE_SHORT[startB]}` : TYRE_SHORT[startB],
        },
        {
          code: 'Plan C',
          recommended: false,
          startTyre: startC as TyreCompoundKey,
          title: tr(`Früher Undercut: ${TYRE_LONG[startC]} → Hard`, `Early Undercut: ${TYRE_LONG[startC]} → Hard`),
          window: tr(`Früh (~Min ${earlyMin})`, `Early (~min ${earlyMin})`),
          stint: `${TYRE_SHORT[startC]} → RH`,
        },
      ]
    }

    const bStart = pickDry('soft')
    const bEnd = bStart === 'soft' ? pickDry('hard') : pickDry('soft')
    const cStart = pickDry('hard')
    const cEnd = cStart === 'hard' ? pickDry('soft') : pickDry('hard')
    const seqA =
      stopsEst === 1
        ? `${TYRE_SHORT[autoRec]} → ${TYRE_SHORT[autoRec]}`
        : stopsEst >= 2
          ? `${TYRE_SHORT[autoRec]} → ${TYRE_SHORT[bStart]} → ${TYRE_SHORT[autoRec]}`
          : TYRE_SHORT[autoRec]
    return [
      {
        code: 'Plan A',
        recommended: true,
        startTyre: autoRec as TyreCompoundKey,
        title: tr(`Ausgewogen: ${seqA}`, `Balanced: ${seqA}`),
        window: stopsEst >= 1 ? tr(`Mitte (~Min ${midMin})`, `Mid (~min ${midMin})`) : tr('Kein Stopp', 'No stop'),
        stint: `${seqA} (~${Math.round(stintMin)}m/Stint)`,
      },
      {
        code: 'Plan B',
        recommended: false,
        startTyre: bStart as TyreCompoundKey,
        title:
          stopsEst >= 1
            ? tr(`Früher Undercut: ${TYRE_LONG[bStart]} → ${TYRE_LONG[bEnd]}`, `Early Undercut: ${TYRE_LONG[bStart]} → ${TYRE_LONG[bEnd]}`)
            : tr(`${TYRE_LONG[bStart]}-Attacke`, `${TYRE_LONG[bStart]} Attack`),
        window: stopsEst >= 1 ? tr(`Früh (~Min ${earlyMin})`, `Early (~min ${earlyMin})`) : tr('Kein Stopp', 'No stop'),
        stint: stopsEst >= 1 ? `${TYRE_SHORT[bStart]} → ${TYRE_SHORT[bEnd]}` : TYRE_SHORT[bStart],
      },
      {
        code: 'Plan C',
        recommended: false,
        startTyre: cStart as TyreCompoundKey,
        title:
          stopsEst >= 1
            ? tr(`Langer Overcut: ${TYRE_LONG[cStart]} → ${TYRE_LONG[cEnd]}`, `Long Overcut: ${TYRE_LONG[cStart]} → ${TYRE_LONG[cEnd]}`)
            : tr(`${TYRE_LONG[cStart]} / Wetter-Flex`, `${TYRE_LONG[cStart]} / Weather Flex`),
        window: stopsEst >= 1 ? tr(`Spät (~Min ${lateMin})`, `Late (~min ${lateMin})`) : tr('FCY / Wetter', 'FCY / weather'),
        stint: stopsEst >= 1 ? `${TYRE_SHORT[cStart]} → ${TYRE_SHORT[cEnd]}` : TYRE_SHORT[cStart],
      },
    ]
  }, [distMode, distValue, trackLengthM, mandatoryStops, pitLoss, startWeather, allowedTyres, tr])

  // Keep GT7 starting tyre live-synced when race parameters (laps/time/stops/pit loss/start weather) change,
  // unless the driver explicitly picked a manual tyre override in Step 4.
  useEffect(() => {
    if (!open || !isGt7 || tyreManuallyPickedRef.current) return
    const activePlan = preflightPlans.find((p) => p.code === chosenPlanCode) || preflightPlans[0]
    if (activePlan && startTyre !== activePlan.startTyre) {
      setStartTyre(activePlan.startTyre)
    }
  }, [open, isGt7, preflightPlans, chosenPlanCode, startTyre])

  if (!open) return null

  const handleSelectSim = (sim: SimId) => {
    setSelectedSim(sim)
    if (sim !== 'GranTurismo7') {
      setDistMode('auto')
      setStartTyre('auto')
    }
  }

  const handleToggleAllowedTyre = (compound: PlayableTyreCompound) => {
    setAllowedTyres((prev) => {
      const has = prev.includes(compound)
      if (has && prev.length <= 1) return prev
      const next = has ? prev.filter((c) => c !== compound) : ALL_TYRES.filter((c) => prev.includes(c) || c === compound)
      if (has && startTyre === compound) {
        tyreManuallyPickedRef.current = false
      }
      if (has) {
        const hasWet = next.includes('inter') || next.includes('wet')
        if (!hasWet && startWeather !== 'dry') {
          setStartWeather('dry')
          tyreManuallyPickedRef.current = false
        }
      }
      return next
    })
  }

  const handleSubmit = async () => {
    if (saving) return
    setSaving(true)
    try {
      const matched = chosenPlanCode ? preflightPlans.find((p) => p.code === chosenPlanCode) : null
      const safeStartTyre: TyreCompoundKey =
        isGt7 && startTyre !== 'auto' && startTyre !== 'slick' && !allowedTyres.includes(startTyre)
          ? (preflightPlans.find((p) => p.code === chosenPlanCode)?.startTyre || preflightPlans[0].startTyre)
          : startTyre
      await onConfirm(
        selectedSim,
        {
          mode: 'race',
          distance_override_mode: distMode,
          distance_override_value: distMode === 'auto' ? 0 : Math.max(1, distValue || 1),
          tyre_compound_override: isGt7 ? safeStartTyre : 'auto',
          allowed_tyre_compounds: isGt7 ? allowedTyres : ALL_TYRES,
          mandatory_pit_stops: mandatoryStops,
          mandatory_tyre_change: mandatoryStops > 0 ? mandatoryTyreChange : false,
          pit_stop_loss_s: Math.max(5, Math.min(120, pitLoss || 30)),
          safety_margin_laps: Math.max(0.2, Math.min(5, safetyMargin || 1.0)),
          weather_override: 'auto',
          preflight_game: selectedSim,
          preflight_track_name: isGt7 ? trackName : '',
          preflight_track_length_m: isGt7 ? trackLengthM : 0,
        },
        matched ? { code: matched.code, title: matched.title } : null
      )
    } finally {
      setSaving(false)
    }
  }

  const activePillCls = 'bg-cyan-500/20 text-cyan-300 border-cyan-400 font-bold'
  const idleBtnCls = 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'

  return (
    <div className="fixed inset-0 z-50 bg-carbon-950/80 backdrop-blur-sm flex items-center justify-center p-2.5 sm:p-4">
      <div className="w-full max-w-2xl max-h-[92dvh] flex flex-col bg-carbon-900 border border-carbon-700 rounded-xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-4 sm:px-5 py-3.5 border-b border-carbon-700 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 rounded-lg bg-carbon-950 border border-carbon-800 flex items-center justify-center shrink-0">
              <Flag className="w-4 h-4 text-cyan-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm sm:text-base font-bold text-slate-100 truncate">
                {tr('Pre-Race Preflight Check', 'Pre-Race Preflight Check')}
              </h2>
              <p className="text-[11px] text-slate-400 truncate">
                {tr(
                  'Spiel & Rennparameter kurz prüfen — danach öffnet sich die Live-Pitwall.',
                  'Quickly confirm simulator & race rules — then launch the live Pitwall.'
                )}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onDismiss}
            title={tr('Schließen', 'Close')}
            className="p-2 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-300 hover:border-cyan-400/70 transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Scrollable body (decoupled from grid for iOS Safari) */}
        <div className="flex-1 min-h-0 overflow-y-auto p-4 sm:p-5 space-y-4">
          {/* Read-only System Status Bar (flat recessed — never looks clickable) */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-carbon-950 border border-carbon-800 text-[11px]">
            <div className="flex items-center gap-2 text-slate-400">
              <span className={`w-2 h-2 rounded-full ${simhubConnected ? 'bg-emerald-400' : 'bg-slate-500'}`} />
              <span className={simhubConnected ? 'text-emerald-300 font-semibold' : 'text-slate-400'}>
                {simhubConnected ? tr('Telemetrie bereit', 'Telemetry ready') : tr('Telemetrie Standby', 'Telemetry standby')}
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <Radio className={`w-3.5 h-3.5 ${radioEnabled ? 'text-emerald-400' : 'text-amber-400'}`} />
              <span className={radioEnabled ? 'text-emerald-300 font-semibold' : 'text-amber-300 font-semibold'}>
                {radioEnabled ? tr('Renn-Funk EIN', 'Race Radio ON') : tr('Renn-Funk AUS', 'Race Radio OFF')}
              </span>
            </div>
          </div>

          {/* Step 1: Simulator */}
          <div className="space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Gamepad2 className="w-3.5 h-3.5 text-cyan-400" />
              {tr('1. Simulator wählen', '1. Select Simulator')}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {SIM_OPTIONS.map((sim) => {
                const active = selectedSim === sim.id
                return (
                  <button
                    key={sim.id}
                    type="button"
                    onClick={() => handleSelectSim(sim.id)}
                    className={`text-left px-3 py-2.5 rounded-lg border transition ${
                      active ? activePillCls : idleBtnCls
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-sm font-extrabold tracking-tight">{sim.short}</span>
                      {active && <span className="text-xs font-extrabold">✓</span>}
                    </div>
                    <div className="text-[10px] text-slate-400 leading-tight mt-0.5 font-normal">
                      {tr(sim.hintDe, sim.hintEn)}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Optional GT7 Track Picker (enables track-aware Pre-Race strategy & AI sanity check before green flag!) */}
          {isGt7 && (
            <div className="bg-carbon-950 border border-carbon-800 rounded-xl p-3.5 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                  <MapPin className="w-3.5 h-3.5 text-cyan-400" />
                  {tr('Strecke (optional — für exakte Pre-Race-Strategie)', 'Track (optional — for track-aware Pre-Race strategy)')}
                </span>
                {trackName && (
                  <button
                    type="button"
                    onClick={() => {
                      setTrackName('')
                      setTrackLengthM(0)
                      setTrackQuery('')
                    }}
                    className="text-[11px] text-slate-400 hover:text-cyan-300 transition"
                  >
                    {tr('Auf Auto zurücksetzen', 'Reset to Auto')}
                  </button>
                )}
              </div>

              {trackName ? (
                <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-cyan-500/15 border border-cyan-400 text-xs text-cyan-200">
                  <span className="font-bold truncate">
                    ✓ {trackName}
                    {trackLengthM > 300 ? ` (${(trackLengthM / 1000).toFixed(2)} km)` : ''}
                  </span>
                </div>
              ) : (
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={trackQuery}
                    onChange={(e) => setTrackQuery(e.target.value)}
                    placeholder={tr(
                      'GT7-Strecke suchen (z. B. Spa, Red Bull Ring, Monza) oder leer für Auto...',
                      'Search GT7 track (e.g. Spa, Red Bull Ring, Monza) or leave blank for Auto...'
                    )}
                    className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-carbon-900 border border-carbon-600 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
                  />
                </div>
              )}

              {!trackName && filteredCatalog.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {filteredCatalog.map((t) => (
                    <button
                      key={`${t.track_id}-${t.track_name}`}
                      type="button"
                      onClick={() => {
                        setTrackName(t.track_name)
                        setTrackLengthM(t.length_m)
                        setTrackQuery('')
                      }}
                      className="px-2.5 py-1 rounded-lg text-[11px] bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 transition"
                    >
                      {t.track_name}
                      {t.length_m > 300 ? ` · ${(t.length_m / 1000).toFixed(1)} km` : ''}
                    </button>
                  ))}
                </div>
              )}

              {!trackName && !trackQuery.trim() && recentTracks.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] text-slate-500 uppercase tracking-wider">
                    {tr('Zuletzt gefahren', 'Recently driven')}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {recentTracks.map((t) => (
                      <button
                        key={`rec-${t.track_name}`}
                        type="button"
                        onClick={() => {
                          setTrackName(t.track_name)
                          setTrackLengthM(t.length_m)
                        }}
                        className="px-2.5 py-1 rounded-lg text-[11px] bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 transition"
                      >
                        {t.track_name}
                        {t.length_m > 300 ? ` · ${(t.length_m / 1000).toFixed(1)} km` : ''}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Step 2: Race Format / Distance */}
          <div className="bg-carbon-950 border border-carbon-800 rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Timer className="w-3.5 h-3.5 text-cyan-400" />
                {tr('2. Renndistanz / Format', '2. Race Distance / Format')}
              </span>
              <div className="inline-flex rounded-lg bg-carbon-900 border border-carbon-700 p-0.5 text-[11px] gap-0.5">
                <button
                  type="button"
                  onClick={() => setDistMode('auto')}
                  className={`px-2.5 py-1 rounded-md border transition ${
                    distMode === 'auto'
                      ? activePillCls
                      : 'border-transparent text-slate-400 hover:text-slate-100'
                  }`}
                >
                  {tr('Auto (Sim)', 'Auto (Sim)')}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setDistMode('time_min')
                    if (!distValue || distValue <= 0) setDistValue(60)
                  }}
                  className={`px-2.5 py-1 rounded-md border transition ${
                    distMode === 'time_min'
                      ? activePillCls
                      : 'border-transparent text-slate-400 hover:text-slate-100'
                  }`}
                >
                  {tr('Zeit (Min)', 'Time (min)')}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setDistMode('laps')
                    if (!distValue || distValue <= 0) setDistValue(10)
                  }}
                  className={`px-2.5 py-1 rounded-md border transition ${
                    distMode === 'laps'
                      ? activePillCls
                      : 'border-transparent text-slate-400 hover:text-slate-100'
                  }`}
                >
                  {tr('Runden', 'Laps')}
                </button>
              </div>
            </div>

            {distMode === 'time_min' && (
              <div className="flex flex-wrap items-center gap-1.5">
                {[15, 30, 45, 60, 90].map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setDistValue(m)}
                    className={`px-3 py-1.5 rounded-lg text-xs border transition ${
                      distValue === m ? activePillCls : idleBtnCls
                    }`}
                  >
                    {m} min
                  </button>
                ))}
                <div className="flex items-center gap-1.5 ml-auto">
                  <input
                    type="number"
                    min={1}
                    max={1440}
                    value={distValue || ''}
                    onChange={(e) => setDistValue(Math.max(1, Number(e.target.value) || 0))}
                    className="w-20 px-2.5 py-1.5 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 text-center focus:outline-none focus:border-cyan-400"
                  />
                  <span className="text-[11px] text-slate-400">min</span>
                </div>
              </div>
            )}

            {distMode === 'laps' && (
              <div className="flex flex-wrap items-center gap-1.5">
                {[5, 7, 10, 15, 20, 30].map((l) => (
                  <button
                    key={l}
                    type="button"
                    onClick={() => setDistValue(l)}
                    className={`px-3 py-1.5 rounded-lg text-xs border transition ${
                      distValue === l ? activePillCls : idleBtnCls
                    }`}
                  >
                    {l} {tr('R', 'L')}
                  </button>
                ))}
                <div className="flex items-center gap-1.5 ml-auto">
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={distValue || ''}
                    onChange={(e) => setDistValue(Math.max(1, Number(e.target.value) || 0))}
                    className="w-20 px-2.5 py-1.5 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 text-center focus:outline-none focus:border-cyan-400"
                  />
                  <span className="text-[11px] text-slate-400">{tr('Runden', 'Laps')}</span>
                </div>
              </div>
            )}

            {distMode === 'auto' && (
              <p className="text-[11px] text-slate-400">
                {isGt7
                  ? tr(
                      'Rundenrennen werden von GT7 automatisch per UDP erkannt. Nur für Zeitrennen (z. B. 60 Min) bitte oben „Zeit (Min)“ wählen.',
                      'GT7 lap races are detected automatically via UDP. Only select "Time (min)" above for timed races (e.g. 60 min).'
                    )
                  : tr(
                      'Restzeit & Runden werden automatisch live vom Simulator übernommen.',
                      'Remaining time and laps are read automatically from the simulator.'
                    )}
              </p>
            )}
          </div>

          {/* Step 2b: Pit Rules & Fuel Reserve (grouped right after Distance = all Race Parameters first!) */}
          <div className="bg-carbon-950 border border-carbon-800 rounded-xl p-3.5 space-y-3">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Fuel className="w-3.5 h-3.5 text-cyan-400" />
              {tr('2b. Boxenstopp-Regeln & Sprit-Reserve', '2b. Pit Rules & Fuel Margin')}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Pflichtstopps', 'Mandatory Stops')}
                </div>
                <div className="flex gap-1.5">
                  {[0, 1, 2].map((n) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => {
                        setMandatoryStops(n)
                        if (n === 0) setMandatoryTyreChange(false)
                      }}
                      className={`flex-1 py-1.5 rounded-lg text-xs font-mono border transition ${
                        mandatoryStops === n ? activePillCls : idleBtnCls
                      }`}
                    >
                      {n === 0 ? tr('Keine', 'None') : `${n}×`}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Boxenverlust (Sek.)', 'Pit Stop Loss (s)')}
                </div>
                <input
                  type="number"
                  min={5}
                  max={120}
                  value={pitLoss}
                  onChange={(e) => setPitLoss(Number(e.target.value) || 30)}
                  className="w-full px-3 py-1.5 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 focus:outline-none focus:border-cyan-400"
                />
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {tr('Sprit-Reserve (Runden)', 'Fuel Margin (laps)')}
                </div>
                <input
                  type="number"
                  step={0.2}
                  min={0.2}
                  max={5}
                  value={safetyMargin}
                  onChange={(e) => setSafetyMargin(Number(e.target.value) || 1.0)}
                  className="w-full px-3 py-1.5 rounded-lg bg-carbon-900 border border-carbon-600 text-xs font-mono font-bold text-slate-100 focus:outline-none focus:border-cyan-400"
                />
              </div>
            </div>
            <div className="pt-1 border-t border-carbon-800/80 flex flex-wrap items-center justify-between gap-2">
              <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <CloudRain className="w-3.5 h-3.5 text-cyan-400" />
                {tr('Start-Wetter', 'Start Weather')}
              </div>
              <div className="inline-flex rounded-lg bg-carbon-900 border border-carbon-700 p-0.5 text-[11px] gap-0.5">
                {(
                  [
                    { id: 'dry', label: tr('Trocken', 'Dry') },
                    { id: 'wet', label: tr('Regen (IM)', 'Rain (IM)') },
                    { id: 'heavy_rain', label: tr('Starkregen (W)', 'Heavy Rain (W)') },
                  ] as const
                ).map((w) => (
                  <button
                    key={w.id}
                    type="button"
                    onClick={() => {
                      setStartWeather(w.id)
                      tyreManuallyPickedRef.current = false
                    }}
                    className={`px-2.5 py-1 rounded-md border transition ${
                      startWeather === w.id
                        ? activePillCls
                        : 'border-transparent text-slate-400 hover:text-slate-100'
                    }`}
                  >
                    {w.label}
                  </button>
                ))}
              </div>
            </div>
            {mandatoryStops > 0 && (
              <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer select-none pt-1">
                <input
                  type="checkbox"
                  checked={mandatoryTyreChange}
                  onChange={(e) => setMandatoryTyreChange(e.target.checked)}
                  className="rounded border-carbon-600 bg-carbon-900 text-cyan-500"
                />
                <span>{tr('Pflicht-Reifenwechsel beim Boxenstopp', 'Mandatory tyre change at pit stop')}</span>
              </label>
            )}
          </div>

          {/* Step 3: Strategy Selection (auto-selects matching GT7 starting tyre in Step 4!) */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Flag className="w-3.5 h-3.5 text-cyan-400" />
                {tr('3. Strategie wählen', '3. Select Strategy')}
              </div>
              <span className="text-[10px] text-slate-500">
                {chosenPlanCode
                  ? tr(`Gewählt: ${chosenPlanCode} (Klick zum Zurücksetzen)`, `Selected: ${chosenPlanCode} (click to reset)`)
                  : tr('Auto = Plan A empfohlen', 'Auto = Plan A recommended')}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {preflightPlans.map((p) => {
                const isSelected = chosenPlanCode === p.code
                return (
                  <button
                    key={p.code}
                    type="button"
                    onClick={() => {
                      if (chosenPlanCode === p.code) {
                        setChosenPlanCode('')
                      } else {
                        setChosenPlanCode(p.code)
                        tyreManuallyPickedRef.current = false
                        if (isGt7 && startTyre !== 'inter' && startTyre !== 'wet') {
                          setStartTyre(p.startTyre)
                        }
                      }
                    }}
                    className={`text-left p-2.5 rounded-lg border transition flex flex-col justify-between gap-1.5 ${
                      isSelected
                        ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                        : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[11px] font-extrabold uppercase tracking-wider text-cyan-300">
                        {p.code}
                      </span>
                      {isSelected ? (
                        <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-cyan-500/25 text-cyan-200 border border-cyan-400">
                          ✓ {tr('AKTIV', 'ACTIVE')}
                        </span>
                      ) : p.recommended ? (
                        <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-400/50">
                          {tr('EMPFOHLEN', 'REC')}
                        </span>
                      ) : null}
                    </div>
                    <div className="text-xs font-bold leading-snug text-slate-100">{p.title}</div>
                    <div className="text-[10px] font-mono text-slate-400 flex items-center justify-between gap-1 pt-1 border-t border-carbon-700/70">
                      <span className="truncate">{p.stint}</span>
                      <span className="shrink-0 text-slate-500">{p.window}</span>
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Step 4: Start Tyre (GT7) — pre-selected by chosen strategy, freely overridable (e.g. IM / W for rain!) */}
          {isGt7 && (() => {
            const activePlan = preflightPlans.find((p) => p.code === chosenPlanCode) || preflightPlans[0]
            const recKey = activePlan.startTyre
            const recLabel =
              recKey === 'soft'
                ? 'Soft (RS)'
                : recKey === 'hard'
                  ? 'Hard (RH)'
                  : recKey === 'inter'
                    ? 'Inter (IM)'
                    : recKey === 'wet'
                      ? 'Wet (W)'
                      : 'Medium (RM)'
            return (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <Wrench className="w-3.5 h-3.5 text-cyan-400" />
                    {tr('4. Startreifen (GT7)', '4. Starting Tyre (GT7)')}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] text-slate-500">
                      {tr('Häkchen abwählen = im Rennen gesperrt', 'Uncheck = locked in this race')}
                    </span>
                    <div className="text-[11px] text-slate-400 bg-carbon-950 border border-carbon-800 rounded-md px-2 py-0.5">
                      {tr(`Passend zu ${activePlan.code}`, `For ${activePlan.code}`)}:{' '}
                      <strong className="text-emerald-300">{recLabel}</strong>
                    </div>
                  </div>
                </div>
                <TyreCompoundSelector
                  value={startTyre}
                  allowedCompounds={allowedTyres}
                  onToggleAllowed={handleToggleAllowedTyre}
                  onChange={(next) => {
                    tyreManuallyPickedRef.current = true
                    setStartTyre(next)
                  }}
                />
              </div>
            )
          })()}
        </div>

        {/* Footer — ONE clear Primary Action Button + neutral Secondary Skip */}
        <div className="px-4 sm:px-5 py-3.5 border-t border-carbon-700 bg-carbon-900 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
          <button
            type="button"
            onClick={onDismiss}
            className="px-3.5 py-2 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-100 hover:border-cyan-400/70 transition"
          >
            {tr('Überspringen', 'Skip')}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSubmit}
            className="inline-flex items-center justify-center gap-2 px-5 py-2 rounded-lg text-sm font-bold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 transition disabled:opacity-60"
          >
            {saving ? <CheckCircle2 className="w-4 h-4 animate-pulse" /> : <Play className="w-4 h-4 fill-current" />}
            <span>{tr('Rennen fahren', 'Start Race Pitwall')}</span>
          </button>
        </div>
      </div>
    </div>
  )
}
