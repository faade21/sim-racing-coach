import React, { useEffect, useRef, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  KeyRound,
  Pencil,
  Radio,
  RefreshCw,
  Save,
  Shield,
  Trash2,
  UserPlus,
  Volume2,
  X,
  XCircle,
} from 'lucide-react'
import { api } from '../api'
import type {
  AISettingsPublic,
  AISettingsUpdate,
  AuthMeResponse,
  GT7UDPStatus,
  LiveStatus,
} from '../types'

export type SettingsTab = 'llm' | 'radio' | 'simhub' | 'auth'

interface Props {
  initialTab: SettingsTab
  live: LiveStatus | null
  onClose: () => void
  onSaved: () => Promise<void>
}

const GEMINI_LLM_PRESETS = ['gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.5-flash-lite']
const OPENAI_LLM_PRESETS = ['gpt-4o-mini', 'gpt-4.1-mini']
const GEMINI_TTS_PRESETS = ['gemini-2.5-flash-preview-tts', 'gemini-3.8-flash-lite-tts']
const OPENAI_TTS_PRESETS = ['tts-1', 'gpt-4o-mini-tts']
const IMAGE_MODEL_PRESETS = ['gemini-3.1-flash-image', 'gemini-3.1-flash-lite-image', 'imagen-3.0-generate-002']

export const SettingsModal: React.FC<Props> = ({ initialTab, live, onClose, onSaved }) => {
  const [tab, setTab] = useState<SettingsTab>(initialTab)
  const [cfg, setCfg] = useState<AISettingsPublic | null>(null)
  const [tokenInput, setTokenInput] = useState('')
  const [ttsTokenInput, setTtsTokenInput] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState<string | null>(null)

  const [testingLLM, setTestingLLM] = useState(false)
  const [llmTestResult, setLlmTestResult] = useState<{ ok: boolean; message: string } | null>(null)

  const [testingRadio, setTestingRadio] = useState(false)
  const [radioTestResult, setRadioTestResult] = useState<{
    ok: boolean
    message: string
    audio_url: string | null
  } | null>(null)
  const audioRef = useRef<HTMLAudioElement>(null)

  const [authInfo, setAuthInfo] = useState<AuthMeResponse | null>(null)
  const [firstAdminUser, setFirstAdminUser] = useState('')
  const [firstAdminPass, setFirstAdminPass] = useState('')
  const [editingPassUser, setEditingPassUser] = useState<string | null>(null)
  const [editingPassValue, setEditingPassValue] = useState('')
  const [renamingUser, setRenamingUser] = useState<string | null>(null)
  const [renamingValue, setRenamingValue] = useState('')
  const [newUserName, setNewUserName] = useState('')
  const [newUserPass, setNewUserPass] = useState('')
  const [newUserRole, setNewUserRole] = useState<'spectator' | 'driver'>('spectator')
  const [authMsg, setAuthMsg] = useState<{ ok: boolean; text: string } | null>(null)

  const [gt7Catalog, setGt7Catalog] = useState<{
    cars_count: number
    tracks_count: number
    using_local_override: boolean
    last_checked_utc: string
    last_updated_utc: string
    source: string
    auto_refresh_days: number
  } | null>(null)
  const [refreshingGt7, setRefreshingGt7] = useState(false)
  const [gt7Msg, setGt7Msg] = useState<{ ok: boolean; text: string } | null>(null)

  const [trackCatalog, setTrackCatalog] = useState<{
    manifest_tracks_count: number
    cached_tracks_count: number
    last_checked_utc: string
    last_updated_utc: string
    source: string
    license: string
    auto_refresh_days: number
  } | null>(null)
  const [refreshingTracks, setRefreshingTracks] = useState(false)
  const [tracksMsg, setTracksMsg] = useState<{ ok: boolean; text: string } | null>(null)

  const [gt7Udp, setGt7Udp] = useState<GT7UDPStatus | null>(null)
  const [gt7UdpDirty, setGt7UdpDirty] = useState(false)

  useEffect(() => {
    api.getAISettings().then(setCfg).catch(() => {})
    api.authMe().then(setAuthInfo).catch(() => {})
    api.getGT7CatalogStatus().then(setGt7Catalog).catch(() => {})
    api.getTrackDataCatalogStatus().then(setTrackCatalog).catch(() => {})
    api.getGT7UDPSettings().then(setGt7Udp).catch(() => {})
  }, [])

  // Live-refresh GT7 native UDP diagnostics every 2.5s while viewing the SimHub & GT7 tab
  useEffect(() => {
    if (tab !== 'simhub') return
    const timer = window.setInterval(() => {
      api
        .getGT7UDPSettings()
        .then((fresh) => {
          setGt7Udp((prev) => {
            if (!prev || !gt7UdpDirty) return fresh
            // Keep unsaved form fields intact while updating live counters/status
            return {
              ...prev,
              listening: fresh.listening,
              connected: fresh.connected,
              packets_per_sec: fresh.packets_per_sec,
              forwarded_per_sec: fresh.forwarded_per_sec,
              total_packets: fresh.total_packets,
              total_forwarded: fresh.total_forwarded,
              last_packet_size: fresh.last_packet_size,
              last_sender_ip: fresh.last_sender_ip,
              car_on_track: fresh.car_on_track,
              is_paused: fresh.is_paused,
              is_loading: fresh.is_loading,
              error: fresh.error,
            }
          })
        })
        .catch(() => {})
    }, 2500)
    return () => window.clearInterval(timer)
  }, [tab, gt7UdpDirty])

  const saveCurrent = async (): Promise<boolean> => {
    if (!cfg) return false
    setSaving(true)
    setSaveMsg(null)
    try {
      const patch: AISettingsUpdate = {
        ai_provider: cfg.ai_provider,
        ai_base_url: cfg.ai_base_url,
        ai_api_version: cfg.ai_api_version,
        ai_model: cfg.ai_model,
        tts_provider: cfg.tts_provider,
        tts_base_url: cfg.tts_base_url,
        tts_model: cfg.tts_model,
        tts_voice_gender: cfg.tts_voice_gender,
        tts_voice_name: cfg.tts_voice_name,
        radio_effect_preset: cfg.radio_effect_preset,
        radio_beep_enabled: cfg.radio_beep_enabled,
        pit_radio_enabled: cfg.pit_radio_enabled,
        pit_radio_max_focus_corners: cfg.pit_radio_max_focus_corners,
        image_model: cfg.image_model,
        auto_generate_car_images: cfg.auto_generate_car_images,
      }
      if (tokenInput.trim()) patch.ai_api_key = tokenInput.trim()
      if (ttsTokenInput.trim()) patch.tts_api_key = ttsTokenInput.trim()

      const updated = await api.updateAISettings(patch)
      setCfg(updated)
      setTokenInput('')
      setTtsTokenInput('')
      setSaveMsg('Gespeichert!')
      await onSaved()
      return true
    } catch (err) {
      setSaveMsg(`Fehler: ${err instanceof Error ? err.message : String(err)}`)
      return false
    } finally {
      setSaving(false)
    }
  }

  const saveAuthSettings = async (): Promise<boolean> => {
    if (!authInfo) return false
    setSaving(true)
    setSaveMsg(null)
    setAuthMsg(null)
    try {
      const hasDriverAccount = authInfo.users.some((u) => u.role === 'driver')
      const needsFirstAdmin = authInfo.auth_enabled && !hasDriverAccount
      if (needsFirstAdmin && (!firstAdminUser.trim() || firstAdminPass.trim().length < 3)) {
        setSaveMsg('Fehler: Bitte Benutzername & Passwort (min. 3 Zeichen) für das erste Fahrer-Konto angeben.')
        return false
      }

      const updated = await api.authConfigure({
        auth_enabled: authInfo.auth_enabled,
        allow_public_spectator: authInfo.allow_public_spectator,
        driver_username: needsFirstAdmin ? firstAdminUser.trim() : undefined,
        driver_password: needsFirstAdmin ? firstAdminPass.trim() : undefined,
      })

      if (needsFirstAdmin) {
        await api.authLogin(firstAdminUser.trim(), firstAdminPass.trim())
        setFirstAdminUser('')
        setFirstAdminPass('')
      }
      const fresh = await api.authMe()
      setAuthInfo(fresh || updated)
      setSaveMsg('Zugangs-Einstellungen gespeichert!')
      await onSaved()
      return true
    } catch (err) {
      setSaveMsg(`Fehler: ${err instanceof Error ? err.message : String(err)}`)
      return false
    } finally {
      setSaving(false)
    }
  }

  const saveGT7UdpSettings = async (): Promise<boolean> => {
    if (!gt7Udp) return false
    setSaving(true)
    setSaveMsg(null)
    try {
      const updated = await api.updateGT7UDPSettings({
        enabled: gt7Udp.enabled,
        playstation_ip: gt7Udp.playstation_ip.trim(),
        heartbeat_port: Number(gt7Udp.heartbeat_port) || 33739,
        listen_port: Number(gt7Udp.listen_port) || 33740,
        packet_type: gt7Udp.packet_type,
        forward_enabled: gt7Udp.forward_enabled,
        forward_host: gt7Udp.forward_host.trim() || '127.0.0.1',
        forward_port: Number(gt7Udp.forward_port) || 33741,
      })
      setGt7Udp(updated)
      setGt7UdpDirty(false)
      setSaveMsg(
        updated.error
          ? `Fehler: ${updated.error}`
          : updated.enabled
            ? 'GT7 Direkt-UDP gespeichert & sofort aktiv!'
            : 'GT7 Direkt-UDP deaktiviert (SimHub-Modus aktiv).'
      )
      await onSaved()
      return !updated.error
    } catch (err) {
      setSaveMsg(`Fehler: ${err instanceof Error ? err.message : String(err)}`)
      return false
    } finally {
      setSaving(false)
    }
  }

  const handleFooterSave = async () => {
    if (tab === 'auth') {
      await saveAuthSettings()
    } else if (tab === 'simhub') {
      await saveGT7UdpSettings()
    } else {
      await saveCurrent()
    }
  }
  const handleTestLLM = async () => {
    await saveCurrent()
    setTestingLLM(true)
    setLlmTestResult(null)
    try {
      const res = await api.testLLM()
      setLlmTestResult({ ok: res.ok, message: res.message })
    } catch (err) {
      setLlmTestResult({ ok: false, message: String(err) })
    } finally {
      setTestingLLM(false)
    }
  }

  const handleTestRadio = async () => {
    await saveCurrent()
    setTestingRadio(true)
    setRadioTestResult(null)
    try {
      const res = await api.testRadio()
      setRadioTestResult({ ok: res.ok, message: res.message, audio_url: res.audio_url })
      if (res.ok && res.audio_url) {
        setTimeout(() => {
          if (audioRef.current) {
            audioRef.current.load()
            audioRef.current.play().catch(() => {})
          }
        }, 120)
      }
    } catch (err) {
      setRadioTestResult({ ok: false, message: String(err), audio_url: null })
    } finally {
      setTestingRadio(false)
    }
  }

  if (!cfg) return null

  return (
    <div className="fixed inset-0 bg-black/75 backdrop-blur-sm flex items-center justify-center z-50 p-2 sm:p-4">
      <div className="bg-carbon-900 border border-carbon-600 rounded-xl w-full max-w-2xl shadow-2xl overflow-hidden flex flex-col max-h-[92dvh]">
        {/* Header */}
        <div className="px-3.5 sm:px-5 py-3 border-b border-carbon-700 flex items-center justify-between bg-carbon-950/60">
          <div>
            <h3 className="text-sm font-bold text-slate-100">KI-API, Boxenfunk, SimHub &amp; GT7</h3>
            <p className="text-[11px] text-slate-400">
              Änderungen werden lokal gespeichert und sind sofort ohne Neustart aktiv.
            </p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 p-1.5">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tabs (horizontally scrollable on narrow smartphones) */}
        <div className="px-3 sm:px-5 pt-2 border-b border-carbon-700 flex items-center gap-1 sm:gap-2 bg-carbon-900 overflow-x-auto">
          {[
            { id: 'llm' as const, label: 'KI-API & Modell', icon: Cpu },
            { id: 'radio' as const, label: 'Stimme & Boxenfunk', icon: Radio },
            { id: 'simhub' as const, label: 'SimHub & GT7', icon: Activity },
            { id: 'auth' as const, label: 'Zugang & Beobachter', icon: Shield },
          ].map((t) => {
            const Icon = t.icon
            const active = tab === t.id
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-2 text-xs font-semibold border-b-2 whitespace-nowrap shrink-0 transition ${
                  active
                    ? 'border-cyan-400 text-cyan-300'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                {t.label}
              </button>
            )
          })}
        </div>

        {/* Body */}
        <div className="p-3.5 sm:p-5 overflow-y-auto space-y-4 text-xs flex-1">
          {tab === 'llm' && (
            <>
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">Anbieter / Protokoll</label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    { id: 'gemini' as const, title: 'Google Gemini API', sub: 'Standard (empfohlen)' },
                    {
                      id: 'openai_compatible' as const,
                      title: 'OpenAI-kompatibel',
                      sub: 'OpenAI, OpenRouter, Groq, Ollama',
                    },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() =>
                        setCfg({
                          ...cfg,
                          ai_provider: p.id,
                          ai_model: p.id === 'gemini' ? 'gemini-3.8-flash' : 'gpt-4o-mini',
                          ai_base_url: p.id === 'gemini' ? '' : cfg.ai_base_url || 'https://api.openai.com/v1',
                        })
                      }
                      className={`p-2.5 rounded-lg border text-left transition ${
                        cfg.ai_provider === p.id
                          ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-700 text-slate-300 hover:border-carbon-600'
                      }`}
                    >
                      <div className="font-semibold">{p.title}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">{p.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 font-semibold mb-1">
                    API-Key / Token{' '}
                    {cfg.ai_api_key_set && (
                      <span className="text-emerald-400 font-normal">({cfg.ai_api_key_preview})</span>
                    )}
                  </label>
                  <input
                    type="password"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    placeholder={cfg.ai_api_key_set ? 'Leer lassen um aktuellen Key zu behalten' : 'AIzaSy... / sk-...'}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                  />
                </div>

                <div>
                  <label className="block text-slate-400 font-semibold mb-1">Modell-Name</label>
                  <input
                    type="text"
                    value={cfg.ai_model}
                    onChange={(e) => setCfg({ ...cfg, ai_model: e.target.value })}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                  />
                  <div className="flex flex-wrap gap-1 mt-1.5">
                    {(cfg.ai_provider === 'gemini' ? GEMINI_LLM_PRESETS : OPENAI_LLM_PRESETS).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setCfg({ ...cfg, ai_model: m })}
                        className="px-2 py-0.5 rounded bg-carbon-800 border border-carbon-700 text-[10px] text-slate-300 hover:text-cyan-300"
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="md:col-span-2">
                  <label className="block text-slate-400 font-semibold mb-1">
                    Endpunkt / Base URL {cfg.ai_provider === 'gemini' ? '(optional, leer = Google Standard)' : ''}
                  </label>
                  <input
                    type="text"
                    value={cfg.ai_base_url}
                    onChange={(e) => setCfg({ ...cfg, ai_base_url: e.target.value })}
                    placeholder={
                      cfg.ai_provider === 'gemini'
                        ? 'https://generativelanguage.googleapis.com'
                        : 'https://api.openai.com/v1'
                    }
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                  />
                </div>

                {cfg.ai_provider === 'gemini' && (
                  <div>
                    <label className="block text-slate-400 font-semibold mb-1">API-Version</label>
                    <select
                      value={cfg.ai_api_version}
                      onChange={(e) => setCfg({ ...cfg, ai_api_version: e.target.value as 'v1beta' | 'v1' })}
                      className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 text-slate-100 focus:outline-none focus:border-cyan-400"
                    >
                      <option value="v1beta">v1beta (empfohlen)</option>
                      <option value="v1">v1</option>
                    </select>
                  </div>
                )}
              </div>

              {/* Car Garage Image Generation Settings */}
              <div className="pt-3 border-t border-carbon-800 space-y-2">
                <div className="font-semibold text-slate-200">KI-Fahrzeug-Garage (Autobilder, 1× lokal gecacht)</div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 items-start">
                  <div>
                    <label className="block text-slate-400 font-semibold mb-1">Bild-Modell (Gemini / Imagen)</label>
                    <input
                      type="text"
                      value={cfg.image_model}
                      onChange={(e) => setCfg({ ...cfg, image_model: e.target.value })}
                      className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                    />
                    <div className="flex flex-wrap gap-1 mt-1">
                      {IMAGE_MODEL_PRESETS.map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setCfg({ ...cfg, image_model: m })}
                          className="px-2 py-0.5 rounded bg-carbon-800 border border-carbon-700 text-[10px] text-slate-300 hover:text-cyan-300"
                        >
                          {m}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="pt-5">
                    <label className="inline-flex items-start gap-2 cursor-pointer text-slate-300">
                      <input
                        type="checkbox"
                        checked={cfg.auto_generate_car_images}
                        onChange={(e) => setCfg({ ...cfg, auto_generate_car_images: e.target.checked })}
                        className="mt-0.5 rounded border-carbon-600 bg-carbon-950 text-cyan-400"
                      />
                      <span>
                        Fehlende Fahrzeugbilder automatisch erzeugen
                        <span className="block text-[10px] text-slate-500">
                          Jedes Fahrzeug wird nur einmalig im Showroom-Stil erzeugt und dauerhaft lokal gespeichert.
                        </span>
                      </span>
                    </label>
                  </div>
                </div>
              </div>

              {/* Connection Test */}
              <div className="pt-2 border-t border-carbon-800 flex items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={handleTestLLM}
                  disabled={testingLLM}
                  className="px-3 py-1.5 rounded-lg bg-carbon-800 border border-cyan-500/40 text-cyan-300 font-semibold hover:bg-cyan-500/15 disabled:opacity-40 transition"
                >
                  {testingLLM ? 'Teste Verbindung...' : 'KI-Verbindung testen'}
                </button>
                {llmTestResult && (
                  <div
                    className={`flex items-center gap-1.5 text-[11px] flex-1 ${
                      llmTestResult.ok ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {llmTestResult.ok ? (
                      <CheckCircle2 className="w-4 h-4 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 shrink-0" />
                    )}
                    <span className="truncate">{llmTestResult.message}</span>
                  </div>
                )}
              </div>
            </>
          )}

          {tab === 'radio' && (
            <>
              {/* Gender / Consistent Voice Selection */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">
                  Renningenieur-Stimme (fest fixiert für konstanten Klang)
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    {
                      id: 'male' as const,
                      title: 'Mann',
                      sub: cfg.tts_provider === 'gemini' ? 'Charon (ruhig, tief)' : 'onyx',
                      voice: cfg.tts_provider === 'gemini' ? 'Charon' : 'onyx',
                    },
                    {
                      id: 'female' as const,
                      title: 'Frau',
                      sub: cfg.tts_provider === 'gemini' ? 'Kore (klar, bestimmt)' : 'nova',
                      voice: cfg.tts_provider === 'gemini' ? 'Kore' : 'nova',
                    },
                    {
                      id: 'custom' as const,
                      title: 'Eigene Voice-ID',
                      sub: 'Frei wählbar',
                      voice: cfg.tts_voice_name,
                    },
                  ].map((v) => (
                    <button
                      key={v.id}
                      type="button"
                      onClick={() =>
                        setCfg({
                          ...cfg,
                          tts_voice_gender: v.id,
                          tts_voice_name: v.voice,
                        })
                      }
                      className={`p-2.5 rounded-lg border text-left transition ${
                        cfg.tts_voice_gender === v.id
                          ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-700 text-slate-300 hover:border-carbon-600'
                      }`}
                    >
                      <div className="font-semibold">{v.title}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">{v.sub}</div>
                    </button>
                  ))}
                </div>

                {cfg.tts_voice_gender === 'custom' && (
                  <div className="mt-2">
                    <input
                      type="text"
                      value={cfg.tts_voice_name}
                      onChange={(e) => setCfg({ ...cfg, tts_voice_name: e.target.value })}
                      placeholder="z.B. Charon, Kore, Fenrir, Puck, Aoede"
                      className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                    />
                  </div>
                )}
              </div>

              {/* Pit Radio Sound Effect Preset */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">Boxenfunk-Klang (Audio-Effekt)</label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: 'off' as const, title: 'Aus (Klar)', sub: 'Saubere Studio-Stimme' },
                    {
                      id: 'gt3' as const,
                      title: 'GT3 Boxenfunk',
                      sub: 'Bandpass, Funk-Druck & leichtes Rauschen',
                    },
                    {
                      id: 'heavy' as const,
                      title: 'Stark / Endurance',
                      sub: 'Enges Funkband, kräftiger Funk-Grit',
                    },
                  ].map((fx) => (
                    <button
                      key={fx.id}
                      type="button"
                      onClick={() => setCfg({ ...cfg, radio_effect_preset: fx.id })}
                      className={`p-2.5 rounded-lg border text-left transition ${
                        cfg.radio_effect_preset === fx.id
                          ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-700 text-slate-300 hover:border-carbon-600'
                      }`}
                    >
                      <div className="font-semibold">{fx.title}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">{fx.sub}</div>
                    </button>
                  ))}
                </div>

                <label className="mt-2.5 inline-flex items-center gap-2 cursor-pointer text-slate-300">
                  <input
                    type="checkbox"
                    checked={cfg.radio_beep_enabled}
                    onChange={(e) => setCfg({ ...cfg, radio_beep_enabled: e.target.checked })}
                    className="rounded border-carbon-600 bg-carbon-950 text-cyan-400"
                  />
                  Funk-Startton & Roger-Beep mit Squelch-Klick aktivieren
                </label>
              </div>

              {/* TTS Provider & Model */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-carbon-800">
                <div>
                  <label className="block text-slate-400 font-semibold mb-1">TTS-Provider</label>
                  <select
                    value={cfg.tts_provider}
                    onChange={(e) => {
                      const prov = e.target.value as 'gemini' | 'openai_compatible'
                      setCfg({
                        ...cfg,
                        tts_provider: prov,
                        tts_model: prov === 'gemini' ? 'gemini-2.5-flash-preview-tts' : 'tts-1',
                        tts_voice_name:
                          cfg.tts_voice_gender === 'female'
                            ? prov === 'gemini'
                              ? 'Kore'
                              : 'nova'
                            : prov === 'gemini'
                              ? 'Charon'
                              : 'onyx',
                      })
                    }}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 text-slate-100"
                  >
                    <option value="gemini">Google Gemini TTS</option>
                    <option value="openai_compatible">OpenAI-kompatibel (/audio/speech)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-slate-400 font-semibold mb-1">TTS-Modell</label>
                  <input
                    type="text"
                    value={cfg.tts_model}
                    onChange={(e) => setCfg({ ...cfg, tts_model: e.target.value })}
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100"
                  />
                  <div className="flex flex-wrap gap-1 mt-1">
                    {(cfg.tts_provider === 'gemini' ? GEMINI_TTS_PRESETS : OPENAI_TTS_PRESETS).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setCfg({ ...cfg, tts_model: m })}
                        className="px-2 py-0.5 rounded bg-carbon-800 border border-carbon-700 text-[10px] text-slate-300 hover:text-cyan-300"
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 font-semibold mb-1">
                    Optionaler TTS-Endpunkt (leer = LLM-Endpunkt)
                  </label>
                  <input
                    type="text"
                    value={cfg.tts_base_url}
                    onChange={(e) => setCfg({ ...cfg, tts_base_url: e.target.value })}
                    placeholder="Optional"
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 font-semibold mb-1">
                    Optionaler TTS-Token (leer = LLM-Token)
                  </label>
                  <input
                    type="password"
                    value={ttsTokenInput}
                    onChange={(e) => setTtsTokenInput(e.target.value)}
                    placeholder="Optional"
                    className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100"
                  />
                </div>
              </div>

              {/* Pit Radio Audio Test */}
              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2">
                <div className="flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={handleTestRadio}
                    disabled={testingRadio}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-100 font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition"
                  >
                    <Volume2 className="w-3.5 h-3.5 text-cyan-400" />
                    {testingRadio ? 'Erzeuge Funkspruch...' : 'Boxenfunk-Probe anhören'}
                  </button>
                  {radioTestResult && (
                    <span className={`text-[11px] ${radioTestResult.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {radioTestResult.message}
                    </span>
                  )}
                </div>
                {radioTestResult?.audio_url && (
                  <audio ref={audioRef} controls src={radioTestResult.audio_url} className="w-full h-8" />
                )}
              </div>
            </>
          )}

          {tab === 'simhub' && (
            <div className="space-y-3.5">
              {/* Native GT7 Direct PlayStation UDP Receiver + 1:1 Zero-Copy Relay */}
              {gt7Udp && (
                <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-700 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold text-slate-100">
                        Gran Turismo 7 — Direkter PlayStation-Empfang &amp; UDP-Relay
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        PlayStation als Single Source of Truth (echtes Pause-Flag, 60 Hz, Lenkwinkel) mit optionaler 1:1-Weiterleitung.
                      </div>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                        gt7Udp.error
                          ? 'bg-rose-500/15 text-rose-300 border-rose-500/40'
                          : gt7Udp.connected
                            ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                            : gt7Udp.enabled && gt7Udp.listening
                              ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                              : 'bg-carbon-900 text-slate-400 border-carbon-700'
                      }`}
                    >
                      {gt7Udp.error
                        ? 'PORT-FEHLER'
                        : gt7Udp.connected
                          ? `LIVE • ${gt7Udp.packets_per_sec} Hz`
                          : gt7Udp.enabled && gt7Udp.listening
                            ? `WARTE AUF PS5 (Port ${gt7Udp.listen_port})`
                            : 'AUS'}
                    </span>
                  </div>

                  {/* Enable native GT7 toggle */}
                  <label className="flex items-start gap-2.5 cursor-pointer text-slate-100">
                    <input
                      type="checkbox"
                      checked={gt7Udp.enabled}
                      onChange={(e) => {
                        setGt7UdpDirty(true)
                        setSaveMsg(null)
                        setGt7Udp({ ...gt7Udp, enabled: e.target.checked })
                      }}
                      className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                    />
                    <span>
                      <strong className="block">Nativen GT7 UDP-Empfang aktivieren</strong>
                      <span className="text-[11px] text-slate-400">
                        Während aktiv, wird GT7-Telemetrie von SimHub (Port 20777) automatisch ignoriert — ACC/iRacing/LMU &amp; Lenkrad-Tasten bleiben unberührt.
                      </span>
                    </span>
                  </label>

                  {/* PlayStation & Receiver Ports */}
                  <div
                    className={`grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-2.5 transition ${
                      gt7Udp.enabled ? '' : 'opacity-50'
                    }`}
                  >
                    <div className="sm:col-span-2 md:col-span-2">
                      <label className="block text-slate-400 font-semibold mb-1">
                        PlayStation IP-Adresse
                      </label>
                      <input
                        type="text"
                        value={gt7Udp.playstation_ip}
                        onChange={(e) => {
                          setGt7UdpDirty(true)
                          setGt7Udp({ ...gt7Udp, playstation_ip: e.target.value })
                        }}
                        placeholder="z. B. 192.168.178.42 (leer = passiv)"
                        className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                      />
                    </div>
                    <div>
                      <label className="block text-slate-400 font-semibold mb-1">
                        PS Heartbeat-Port
                      </label>
                      <input
                        type="number"
                        min={1024}
                        max={65535}
                        value={gt7Udp.heartbeat_port}
                        onChange={(e) => {
                          setGt7UdpDirty(true)
                          setGt7Udp({ ...gt7Udp, heartbeat_port: Number(e.target.value) })
                        }}
                        className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                      />
                    </div>
                    <div>
                      <label className="block text-slate-400 font-semibold mb-1">
                        Empfangs-Port (Lokal)
                      </label>
                      <input
                        type="number"
                        min={1024}
                        max={65535}
                        value={gt7Udp.listen_port}
                        onChange={(e) => {
                          setGt7UdpDirty(true)
                          setGt7Udp({ ...gt7Udp, listen_port: Number(e.target.value) })
                        }}
                        className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                      />
                    </div>
                  </div>

                  {/* Packet Type selector */}
                  <div className={gt7Udp.enabled ? '' : 'opacity-50'}>
                    <label className="block text-slate-400 font-semibold mb-1">
                      GT7 Telemetrie-Pakettyp
                    </label>
                    <div className="grid grid-cols-3 gap-2">
                      {[
                        { id: 'A' as const, title: 'Typ A (296 B)', sub: 'Standard & max. kompatibel' },
                        { id: 'B' as const, title: 'Typ B (316 B)', sub: '+ Lenkwinkel & Motion' },
                        { id: '~' as const, title: 'Typ ~ (344 B)', sub: 'Erweitert (GT7 neu)' },
                      ].map((pt) => (
                        <button
                          key={pt.id}
                          type="button"
                          onClick={() => {
                            setGt7UdpDirty(true)
                            setGt7Udp({ ...gt7Udp, packet_type: pt.id })
                          }}
                          className={`p-2 rounded-lg border text-left transition ${
                            gt7Udp.packet_type === pt.id
                              ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                              : 'bg-carbon-800 border-carbon-600 text-slate-300 hover:border-cyan-400/50'
                          }`}
                        >
                          <div className="font-semibold text-[11px]">{pt.title}</div>
                          <div className="text-[10px] text-slate-400">{pt.sub}</div>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* 1:1 Unmodified UDP Forwarding (Relay) */}
                  <div className={`pt-2.5 border-t border-carbon-800 space-y-2.5 ${gt7Udp.enabled ? '' : 'opacity-50'}`}>
                    <label className="flex items-start gap-2.5 cursor-pointer text-slate-100">
                      <input
                        type="checkbox"
                        checked={gt7Udp.forward_enabled}
                        onChange={(e) => {
                          setGt7UdpDirty(true)
                          setGt7Udp({ ...gt7Udp, forward_enabled: e.target.checked })
                        }}
                        className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                      />
                      <span>
                        <strong className="block">UDP-Durchleitung aktivieren (1:1 Relay an SimHub / 3rd-Party)</strong>
                        <span className="text-[11px] text-slate-400">
                          Leitet jedes verschlüsselte Rohpaket unverändert weiter — ideal für SimHub Bass-Shaker &amp; Dashes.
                        </span>
                      </span>
                    </label>

                    {gt7Udp.forward_enabled && (
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pl-6">
                        <div className="sm:col-span-2">
                          <label className="block text-slate-400 font-semibold mb-1">
                            Weiterleitungs-Ziel (IP / Host)
                          </label>
                          <input
                            type="text"
                            value={gt7Udp.forward_host}
                            onChange={(e) => {
                              setGt7UdpDirty(true)
                              setGt7Udp({ ...gt7Udp, forward_host: e.target.value })
                            }}
                            placeholder="127.0.0.1"
                            className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 font-semibold mb-1">
                            Weiterleitungs-Port
                          </label>
                          <input
                            type="number"
                            min={1024}
                            max={65535}
                            value={gt7Udp.forward_port}
                            onChange={(e) => {
                              setGt7UdpDirty(true)
                              setGt7Udp({ ...gt7Udp, forward_port: Number(e.target.value) })
                            }}
                            className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                          />
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Live Diagnostics Readout (Display Well) */}
                  {gt7Udp.enabled && (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">Empfang (PS5)</span>
                        <span className={gt7Udp.connected ? 'text-emerald-400 font-bold' : 'text-slate-400'}>
                          {gt7Udp.packets_per_sec} Hz ({gt7Udp.last_packet_size || 0} B)
                        </span>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">1:1 Relay</span>
                        <span className={gt7Udp.forward_enabled && gt7Udp.connected ? 'text-emerald-400 font-bold' : 'text-slate-400'}>
                          {gt7Udp.forward_enabled ? `${gt7Udp.forwarded_per_sec} Hz` : 'Aus'}
                        </span>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">GT7 Status</span>
                        <span
                          className={
                            gt7Udp.is_paused
                              ? 'text-amber-300 font-bold'
                              : gt7Udp.car_on_track
                                ? 'text-emerald-400 font-bold'
                                : 'text-slate-400'
                          }
                        >
                          {!gt7Udp.connected
                            ? 'Standby'
                            : gt7Udp.is_paused
                              ? 'Pausiert'
                              : gt7Udp.is_loading
                                ? 'Lädt...'
                                : gt7Udp.car_on_track
                                  ? 'Auf Strecke'
                                  : 'Menü'}
                        </span>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">Pakete gesamt</span>
                        <span className="text-slate-200">{gt7Udp.total_packets}</span>
                      </div>
                    </div>
                  )}

                  {gt7Udp.error && (
                    <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-[11px] text-rose-300">
                      {gt7Udp.error}
                    </div>
                  )}

                  <div className="text-[10px] text-slate-400 leading-relaxed bg-carbon-900/70 border border-carbon-800 rounded-lg p-2.5">
                    <strong className="text-slate-200">Zwei flexible Setups möglich:</strong>
                    <br />
                    1) <strong>Coach direkt an PS5 (empfohlen):</strong> PlayStation-IP eintragen, Empfangs-Port{' '}
                    <code className="text-cyan-300">33740</code>, UDP-Durchleitung EIN auf{' '}
                    <code className="text-cyan-300">127.0.0.1:33741</code> — und in SimHub unter GT7-Einstellungen den
                    Empfangs-Port auf <code className="text-cyan-300">33741</code> stellen.
                    <br />
                    2) <strong>Alternativ über SimHub-Forwarding:</strong> SimHub empfängt direkt von der PS5 und leitet per
                    SimHub-GT7-Plugin auf z. B. Port <code className="text-cyan-300">33741</code> weiter — hier dann
                    Empfangs-Port <code className="text-cyan-300">33741</code> eintragen, PlayStation-IP leer lassen und
                    Durchleitung AUS.
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800">
                  <div className="text-[10px] uppercase text-slate-400">Plugin-DLL in SimHub</div>
                  <div
                    className={`mt-1 font-bold flex items-center gap-1.5 ${
                      live?.plugin_installed ? 'text-emerald-400' : 'text-amber-300'
                    }`}
                  >
                    {live?.plugin_installed ? (
                      <>
                        <CheckCircle2 className="w-4 h-4" /> Installiert in SimHub
                      </>
                    ) : (
                      <>
                        <XCircle className="w-4 h-4" /> Noch nicht in SimHub kopiert
                      </>
                    )}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800">
                  <div className="text-[10px] uppercase text-slate-400">Aktiver Telemetrie-Stream</div>
                  <div
                    className={`mt-1 font-bold font-mono tabular-nums ${
                      live?.simhub_connected ? 'text-emerald-400' : 'text-slate-400'
                    }`}
                  >
                    {live?.simhub_connected
                      ? `LIVE • ${live.packets_per_sec} Hz (${live.total_packets_received} Pakete)`
                      : `Wartet auf Pakete (${live?.total_packets_received ?? 0} gesamt)`}
                  </div>
                </div>
              </div>

              {live?.simhub_connected && (
                <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 grid grid-cols-4 gap-2 font-mono tabular-nums text-[11px]">
                  <div>
                    <span className="text-slate-400 block">Spiel</span>
                    {live.game}
                  </div>
                  <div>
                    <span className="text-slate-400 block">Speed</span>
                    {live.speed_kmh} km/h
                  </div>
                  <div>
                    <span className="text-slate-400 block">Gas / Bremse</span>
                    {live.throttle}% / {live.brake}%
                  </div>
                  <div>
                    <span className="text-slate-400 block">Runde / Pos</span>
                    #{live.current_lap} ({live.track_pos_pct}%)
                  </div>
                </div>
              )}

              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2 text-slate-300 leading-relaxed">
                <div className="font-semibold text-slate-100">So prüfst du das C#-Plugin in 30 Sekunden:</div>
                <ol className="list-decimal list-inside space-y-1 text-[11px] text-slate-300">
                  <li>
                    Führe <code className="text-cyan-300">install_simhub_plugin.bat</code> (oder{' '}
                    <code className="text-cyan-300">simhub-plugin\build_and_install.ps1 -Install</code>) als Administrator aus.
                  </li>
                  <li>
                    Starte <strong>SimHub neu</strong> und aktiviere unter <strong>Settings → Plugins</strong> das Plugin{' '}
                    <strong>„AI Racing Coach Bridge“</strong>.
                  </li>
                  <li>
                    Starte ein Rennen (ACC / iRacing / LMU / GT7) <em>oder</em> nutze direkt in SimHub oben rechts{' '}
                    <strong>Replay → Play</strong> — oben springt die Anzeige sofort auf <strong>LIVE (~60 Hz)</strong>!
                  </li>
                </ol>
              </div>

              {/* Gran Turismo 7 Car & Track Signature Database Auto-Updater */}
              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan-400" />
                    <div>
                      <div className="font-semibold text-slate-100">
                        Gran Turismo 7 Datenbank (Autos &amp; Strecken)
                      </div>
                      <div className="text-[10px] text-slate-400">
                        Prüft automatisch alle {gt7Catalog?.auto_refresh_days ?? 7} Tage im Hintergrund • Quelle: gt7-datalogger (MIT)
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={refreshingGt7}
                    onClick={async () => {
                      setRefreshingGt7(true)
                      setGt7Msg(null)
                      try {
                        const res = await api.refreshGT7Catalog()
                        const st = await api.getGT7CatalogStatus()
                        setGt7Catalog(st)
                        setGt7Msg({
                          ok: res.ok,
                          text:
                            res.message +
                            (res.backfilled_sessions > 0
                              ? ` (${res.backfilled_sessions} Session(s) nachbenannt)`
                              : ''),
                        })
                        if (res.backfilled_sessions > 0) {
                          await onSaved()
                        }
                      } catch (err) {
                        setGt7Msg({
                          ok: false,
                          text: `Fehler: ${err instanceof Error ? err.message : String(err)}`,
                        })
                      } finally {
                        setRefreshingGt7(false)
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 text-slate-100 border border-carbon-600 text-xs font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${refreshingGt7 ? 'animate-spin' : ''}`} />
                    {refreshingGt7 ? 'Aktualisiere...' : 'Jetzt aktualisieren'}
                  </button>
                </div>

                {gt7Catalog && (
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">GT7 Fahrzeuge</span>
                      <span className="text-cyan-300 font-bold">{gt7Catalog.cars_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">Strecken-Layouts</span>
                      <span className="text-cyan-300 font-bold">{gt7Catalog.tracks_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">Letztes Update</span>
                      <span className="text-slate-300">
                        {gt7Catalog.last_updated_utc
                          ? new Date(gt7Catalog.last_updated_utc).toLocaleDateString('de-DE')
                          : 'Mitgeliefert'}
                      </span>
                    </div>
                  </div>
                )}

                {gt7Msg && (
                  <div className={`text-[11px] ${gt7Msg.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {gt7Msg.text}
                  </div>
                )}
              </div>

              {/* Official Circuit Corner & Sector Database (Lovely-Sim-Racing/lovely-track-data) */}
              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan-400" />
                    <div>
                      <div className="font-semibold text-slate-100">
                        Offizielle Strecken- &amp; Kurvendaten (ACC / iRacing / LMU / GT7)
                      </div>
                      <div className="text-[10px] text-slate-400">
                        Exakte Kurvennummern, Namen &amp; Sektoren • Quelle: Lovely Sim Racing (CC BY-NC-SA 4.0)
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={refreshingTracks}
                    onClick={async () => {
                      setRefreshingTracks(true)
                      setTracksMsg(null)
                      try {
                        const res = await api.refreshTrackDataCatalog()
                        const st = await api.getTrackDataCatalogStatus()
                        setTrackCatalog(st)
                        setTracksMsg({ ok: res.ok, text: res.message })
                        if (res.ok) await onSaved()
                      } catch (err) {
                        setTracksMsg({
                          ok: false,
                          text: `Fehler: ${err instanceof Error ? err.message : String(err)}`,
                        })
                      } finally {
                        setRefreshingTracks(false)
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 text-slate-100 border border-carbon-600 text-xs font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${refreshingTracks ? 'animate-spin' : ''}`} />
                    {refreshingTracks ? 'Aktualisiere...' : 'Katalog aktualisieren'}
                  </button>
                </div>

                {trackCatalog && (
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">Bekannte Layouts</span>
                      <span className="text-cyan-300 font-bold">{trackCatalog.manifest_tracks_count || 'On-Demand'}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">Lokal gecacht</span>
                      <span className="text-cyan-300 font-bold">{trackCatalog.cached_tracks_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">Letztes Update</span>
                      <span className="text-slate-300">
                        {trackCatalog.last_updated_utc
                          ? new Date(trackCatalog.last_updated_utc).toLocaleDateString('de-DE')
                          : 'Automatisch'}
                      </span>
                    </div>
                  </div>
                )}

                {tracksMsg && (
                  <div className={`text-[11px] ${tracksMsg.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {tracksMsg.text}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === 'auth' && authInfo && (() => {
            const driverCount = authInfo.users.filter((u) => u.role === 'driver').length
            const hasDriverAccount = driverCount > 0
            return (
            <div className="space-y-4">
              {/* Block 1: Zugriffsschutz (nur Checkboxen + ggf. Ersteinrichtung wenn noch kein Fahrer-Konto existiert) */}
              <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-700 space-y-3">
                <div>
                  <div className="font-semibold text-slate-100">Zugriffsschutz im Netzwerk (LAN)</div>
                  <p className="text-[11px] text-slate-400 leading-relaxed mt-0.5">
                    Schützt Einstellungen, Sessions und kostenpflichtige KI-Aufrufe vor fremden Geräten im Netzwerk.
                    Zuschauer (z. B. Freunde oder Spotter) können optional im <strong>Nur-Lesen-Modus</strong> zusehen.
                  </p>
                </div>

                <div className="space-y-2 pt-0.5">
                  <label className="flex items-start gap-2.5 cursor-pointer text-slate-100">
                    <input
                      type="checkbox"
                      checked={authInfo.auth_enabled}
                      onChange={(e) => {
                        setSaveMsg(null)
                        setAuthInfo({ ...authInfo, auth_enabled: e.target.checked })
                      }}
                      className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                    />
                    <span>
                      <strong className="block">Login-Schutz aktivieren</strong>
                      <span className="text-[11px] text-slate-400">
                        Nur angemeldete Fahrer / Admins dürfen Änderungen vornehmen oder KI-Funktionen auslösen.
                      </span>
                    </span>
                  </label>

                  <label
                    className={`flex items-start gap-2.5 pl-6 transition ${
                      authInfo.auth_enabled ? 'cursor-pointer text-slate-200' : 'opacity-45 cursor-not-allowed text-slate-400'
                    }`}
                  >
                    <input
                      type="checkbox"
                      disabled={!authInfo.auth_enabled}
                      checked={authInfo.allow_public_spectator}
                      onChange={(e) => {
                        setSaveMsg(null)
                        setAuthInfo({ ...authInfo, allow_public_spectator: e.target.checked })
                      }}
                      className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                    />
                    <span>
                      <strong className="block">Beobachter ohne Passwort zulassen (Nur-Lesen)</strong>
                      <span className="text-[11px] text-slate-400">
                        Andere Geräte im LAN sehen Live-Telemetrie &amp; Pitwall ohne Login, können aber nichts verändern.
                      </span>
                    </span>
                  </label>
                </div>

                {/* Only shown during very first setup when NO driver/admin account exists yet */}
                {authInfo.auth_enabled && !hasDriverAccount && (
                  <div className="p-3 rounded-lg bg-cyan-500/10 border border-cyan-500/35 space-y-2">
                    <div className="text-[11px] font-bold text-cyan-200">
                      Erstes Fahrer-/Admin-Konto anlegen (für Login-Schutz erforderlich)
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      <div>
                        <label className="block text-slate-300 font-semibold mb-1">Benutzername</label>
                        <input
                          type="text"
                          value={firstAdminUser}
                          onChange={(e) => setFirstAdminUser(e.target.value)}
                          placeholder="z. B. christian"
                          className="w-full bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                        />
                      </div>
                      <div>
                        <label className="block text-slate-300 font-semibold mb-1">Passwort (min. 3 Zeichen)</label>
                        <input
                          type="password"
                          value={firstAdminPass}
                          onChange={(e) => setFirstAdminPass(e.target.value)}
                          placeholder="Passwort festlegen"
                          className="w-full bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Block 2: Benutzerkonten (eine einzige, zentrale Kontenverwaltung inkl. Passwort-Ändern) */}
              <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-700 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-100">
                    Benutzerkonten ({authInfo.users.length})
                  </div>
                  {authMsg && (
                    <span className={`text-[11px] ${authMsg.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {authMsg.text}
                    </span>
                  )}
                </div>

                {authInfo.users.length === 0 ? (
                  <div className="text-[11px] text-slate-500 py-1">
                    Noch keine Konten angelegt. Unten kannst du Fahrer- oder Beobachter-Konten anlegen.
                  </div>
                ) : (
                  <div className="divide-y divide-carbon-800">
                    {authInfo.users.map((u) => {
                      const isLastProtectedDriver = u.role === 'driver' && driverCount <= 1 && authInfo.auth_enabled
                      const isEditingPass = editingPassUser === u.username
                      const isRenaming = renamingUser === u.username
                      return (
                        <div key={u.username} className="py-2 space-y-2">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="font-mono font-semibold text-slate-100 truncate">{u.username}</span>
                              <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-bold shrink-0 ${
                                  u.role === 'driver'
                                    ? 'bg-cyan-500/20 text-cyan-300'
                                    : 'bg-carbon-800 text-slate-400'
                                }`}
                              >
                                {u.role === 'driver' ? 'FAHRER / ADMIN' : 'BEOBACHTER'}
                              </span>
                            </div>
                            <div className="flex items-center gap-1 shrink-0">
                              <button
                                type="button"
                                onClick={() => {
                                  setAuthMsg(null)
                                  setEditingPassUser(null)
                                  setEditingPassValue('')
                                  if (isRenaming) {
                                    setRenamingUser(null)
                                    setRenamingValue('')
                                  } else {
                                    setRenamingUser(u.username)
                                    setRenamingValue(u.username)
                                  }
                                }}
                                className={`inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] border transition ${
                                  isRenaming
                                    ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40'
                                    : 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-cyan-400/70'
                                }`}
                                title={`Benutzernamen von ${u.username} ändern`}
                              >
                                <Pencil className="w-3 h-3" />
                                Umbenennen
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setAuthMsg(null)
                                  setRenamingUser(null)
                                  setRenamingValue('')
                                  if (isEditingPass) {
                                    setEditingPassUser(null)
                                    setEditingPassValue('')
                                  } else {
                                    setEditingPassUser(u.username)
                                    setEditingPassValue('')
                                  }
                                }}
                                className={`inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] border transition ${
                                  isEditingPass
                                    ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40'
                                    : 'bg-carbon-800 text-slate-100 border-carbon-600 hover:border-cyan-400/70'
                                }`}
                                title={`Passwort für ${u.username} ändern`}
                              >
                                <KeyRound className="w-3 h-3" />
                                Passwort
                              </button>
                              <button
                                type="button"
                                disabled={isLastProtectedDriver}
                                onClick={async () => {
                                  setAuthMsg(null)
                                  try {
                                    const updated = await api.authDeleteUser(u.username)
                                    setAuthInfo(updated)
                                    setAuthMsg({ ok: true, text: `Konto „${u.username}“ gelöscht.` })
                                    await onSaved()
                                  } catch (err) {
                                    setAuthMsg({
                                      ok: false,
                                      text: err instanceof Error ? err.message : String(err),
                                    })
                                  }
                                }}
                                className="p-1.5 rounded text-slate-500 hover:text-rose-400 disabled:opacity-30 disabled:cursor-not-allowed"
                                title={
                                  isLastProtectedDriver
                                    ? 'Letztes Fahrer-/Admin-Konto kann bei aktivem Login-Schutz nicht gelöscht werden'
                                    : `Konto ${u.username} löschen`
                                }
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>

                          {isRenaming && (
                            <div className="flex items-center gap-2 pl-2">
                              <input
                                type="text"
                                value={renamingValue}
                                onChange={(e) => setRenamingValue(e.target.value)}
                                placeholder={`Neuer Name für ${u.username} (min. 2 Zeichen)`}
                                className="flex-1 min-w-0 bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100 focus:outline-none focus:border-cyan-400"
                              />
                              <button
                                type="button"
                                disabled={
                                  renamingValue.trim().length < 2 || renamingValue.trim() === u.username
                                }
                                onClick={async () => {
                                  setAuthMsg(null)
                                  const nextName = renamingValue.trim()
                                  try {
                                    const updated = await api.authRenameUser(u.username, nextName)
                                    setAuthInfo(updated)
                                    setRenamingUser(null)
                                    setRenamingValue('')
                                    try {
                                      const saved = localStorage.getItem('simcoach_last_username_v1')
                                      if (!saved || saved.toLowerCase() === u.username.toLowerCase()) {
                                        localStorage.setItem('simcoach_last_username_v1', nextName)
                                      }
                                    } catch {
                                      // ignore storage errors
                                    }
                                    setAuthMsg({
                                      ok: true,
                                      text: `„${u.username}“ umbenannt zu „${nextName}“ (Sessions übernommen).`,
                                    })
                                    await onSaved()
                                  } catch (err) {
                                    setAuthMsg({
                                      ok: false,
                                      text: err instanceof Error ? err.message : String(err),
                                    })
                                  }
                                }}
                                className="px-3 py-1.5 rounded bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition shrink-0"
                              >
                                Übernehmen
                              </button>
                            </div>
                          )}

                          {isEditingPass && (
                            <div className="flex items-center gap-2 pl-2">
                              <input
                                type="password"
                                value={editingPassValue}
                                onChange={(e) => setEditingPassValue(e.target.value)}
                                placeholder={`Neues Passwort für ${u.username} (min. 3 Zeichen)`}
                                className="flex-1 min-w-0 bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100 focus:outline-none focus:border-cyan-400"
                              />
                              <button
                                type="button"
                                disabled={editingPassValue.trim().length < 3}
                                onClick={async () => {
                                  setAuthMsg(null)
                                  try {
                                    const updated = await api.authCreateUser(u.username, editingPassValue.trim(), u.role)
                                    setAuthInfo(updated)
                                    setEditingPassUser(null)
                                    setEditingPassValue('')
                                    setAuthMsg({ ok: true, text: `Passwort für „${u.username}“ geändert.` })
                                  } catch (err) {
                                    setAuthMsg({
                                      ok: false,
                                      text: err instanceof Error ? err.message : String(err),
                                    })
                                  }
                                }}
                                className="px-3 py-1.5 rounded bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition shrink-0"
                              >
                                Übernehmen
                              </button>
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                )}

                <div className="pt-2.5 border-t border-carbon-800 space-y-1.5">
                  <div className="text-[11px] font-semibold text-slate-400">Neues Konto hinzufügen</div>
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                    <input
                      type="text"
                      value={newUserName}
                      onChange={(e) => setNewUserName(e.target.value)}
                      placeholder="Name (z. B. spotter)"
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                    <input
                      type="password"
                      value={newUserPass}
                      onChange={(e) => setNewUserPass(e.target.value)}
                      placeholder="Passwort"
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                    <select
                      value={newUserRole}
                      onChange={(e) => setNewUserRole(e.target.value as 'spectator' | 'driver')}
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    >
                      <option value="spectator">Beobachter</option>
                      <option value="driver">Fahrer / Admin</option>
                    </select>
                    <button
                      type="button"
                      disabled={!newUserName.trim() || newUserPass.trim().length < 3}
                      onClick={async () => {
                        setAuthMsg(null)
                        try {
                          const updated = await api.authCreateUser(
                            newUserName.trim(),
                            newUserPass.trim(),
                            newUserRole
                          )
                          setAuthInfo(updated)
                          setNewUserName('')
                          setNewUserPass('')
                          setAuthMsg({ ok: true, text: 'Konto angelegt!' })
                          await onSaved()
                        } catch (err) {
                          setAuthMsg({
                            ok: false,
                            text: err instanceof Error ? err.message : String(err),
                          })
                        }
                      }}
                      className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded bg-carbon-800 border border-carbon-600 text-slate-100 font-semibold hover:border-cyan-400 disabled:opacity-40 transition"
                    >
                      <UserPlus className="w-3.5 h-3.5" />
                      Hinzufügen
                    </button>
                  </div>
                </div>
              </div>
            </div>
            )
          })()}
        </div>

        {/* Footer — ONE single Save button matching the active tab */}
        <div className="px-4 sm:px-5 py-3 border-t border-carbon-700 bg-carbon-950/60 flex items-center justify-between gap-2">
          <span
            className={`text-xs truncate ${
              saveMsg?.startsWith('Fehler') ? 'text-rose-400' : 'text-emerald-400'
            }`}
          >
            {saveMsg || ''}
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 rounded-lg text-xs text-slate-300 bg-carbon-800 hover:bg-carbon-700"
            >
              Schließen
            </button>
            <button
              type="button"
              onClick={handleFooterSave}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 disabled:opacity-40 transition"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? 'Speichert...' : 'Speichern'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
