import React, { useEffect, useRef, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Info,
  KeyRound,
  Pencil,
  Radio,
  RefreshCw,
  Save,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  UserPlus,
  Volume2,
  X,
  XCircle,
} from 'lucide-react'
import pkg from '../../package.json'
import { api } from '../api'
import { useI18n, type Language } from '../i18n'
import type {
  AISettingsPublic,
  AISettingsUpdate,
  AuthMeResponse,
  GT7UDPStatus,
  LiveStatus,
} from '../types'

export type SettingsTab = 'llm' | 'radio' | 'simhub' | 'auth' | 'about'

interface Props {
  initialTab: SettingsTab
  live: LiveStatus | null
  onClose: () => void
  onSaved: () => Promise<void>
  onOpenSetupWizard?: () => void
}

const EXPERT_MODE_KEY = 'simcoach_expert_settings_v1'
const MIN_PASSWORD_LEN = 5

const GEMINI_LLM_PRESETS = ['gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.5-flash-lite']
const OPENAI_LLM_PRESETS = ['gemma3:4b', 'qwen2.5:7b', 'gpt-4o-mini', 'gpt-4.1-mini']
const GEMINI_TTS_PRESETS = ['gemini-3.8-flash-lite-tts', 'gemini-3.1-flash-tts-preview', 'gemini-2.5-flash-preview-tts']
const OPENAI_TTS_PRESETS = ['tts-1', 'gpt-4o-mini-tts']
const IMAGE_MODEL_PRESETS = ['gemini-3.1-flash-image', 'gemini-3.1-flash-lite-image', 'imagen-3.0-generate-002']

export const SettingsModal: React.FC<Props> = ({
  initialTab,
  live,
  onClose,
  onSaved,
  onOpenSetupWizard,
}) => {
  const { lang, locale, setLang, tr } = useI18n()
  const [tab, setTab] = useState<SettingsTab>(initialTab)
  const [expertMode, setExpertMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem(EXPERT_MODE_KEY) === 'true'
    } catch {
      return false
    }
  })

  const toggleExpertMode = () => {
    setExpertMode((prev) => {
      const next = !prev
      try {
        localStorage.setItem(EXPERT_MODE_KEY, String(next))
      } catch {
        // ignore storage errors
      }
      return next
    })
  }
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
  const [localTtsStatus, setLocalTtsStatus] = useState<{
    available: boolean
    voice: string
    downloaded: boolean
    loaded: boolean
    downloading: boolean
    status: string
    last_error: string
  } | null>(null)
  const [downloadingLocalTts, setDownloadingLocalTts] = useState(false)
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
  const [diagIncludeTraces, setDiagIncludeTraces] = useState(true)
  const [downloadingDiag, setDownloadingDiag] = useState(false)
  const [diagMsg, setDiagMsg] = useState<{ ok: boolean; text: string } | null>(null)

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

  useEffect(() => {
    if (tab !== 'radio' || !cfg) return
    let cancelled = false
    const fetchStatus = () => {
      api
        .getLocalTtsStatus(cfg.language)
        .then((res) => {
          if (!cancelled) setLocalTtsStatus(res)
        })
        .catch(() => {})
    }
    fetchStatus()
    const timer = window.setInterval(fetchStatus, 3000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [tab, cfg?.language, cfg?.tts_provider, cfg?.tts_voice_gender, cfg?.tts_voice_name])

  const defaultVoiceFor = (
    provider: 'gemini' | 'google_cloud_tts' | 'local_piper' | 'openai_compatible',
    gender: 'male' | 'female' | 'custom',
    language: 'de' | 'en',
    currentCustom: string
  ): string => {
    if (gender === 'custom') return currentCustom
    if (provider === 'local_piper') {
      if (language === 'de') return gender === 'female' ? 'de_DE-kerstin-medium' : 'de_DE-thorsten-medium'
      return gender === 'female' ? 'en_US-kristin-medium' : 'en_US-joe-medium'
    }
    if (provider === 'google_cloud_tts') {
      const prefix = language === 'de' ? 'de-DE-Chirp3-HD' : 'en-US-Chirp3-HD'
      return gender === 'female' ? `${prefix}-Kore` : `${prefix}-Charon`
    }
    if (provider === 'openai_compatible') return gender === 'female' ? 'nova' : 'onyx'
    return gender === 'female' ? 'Kore' : 'Charon'
  }

  const handleDownloadLocalTts = async () => {
    if (!cfg || downloadingLocalTts) return
    setDownloadingLocalTts(true)
    try {
      await saveCurrent()
      const res = await api.downloadLocalTtsVoice(cfg.language)
      setLocalTtsStatus(res)
    } catch {
      // ignore
    } finally {
      setDownloadingLocalTts(false)
    }
  }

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
        tts_speech_rate: cfg.tts_speech_rate || 'brisk',
        radio_effect_preset: cfg.radio_effect_preset,
        radio_beep_enabled: cfg.radio_beep_enabled,
        pit_radio_enabled: cfg.pit_radio_enabled,
        pit_radio_max_focus_corners: cfg.pit_radio_max_focus_corners,
        language: cfg.language,
        image_model: cfg.image_model,
        auto_generate_car_images: cfg.auto_generate_car_images,
      }
      if (tokenInput.trim()) patch.ai_api_key = tokenInput.trim()
      if (ttsTokenInput.trim()) patch.tts_api_key = ttsTokenInput.trim()

      const updated = await api.updateAISettings(patch)
      setCfg(updated)
      if (updated.language === 'de' || updated.language === 'en') {
        setLang(updated.language)
      }
      setTokenInput('')
      setTtsTokenInput('')
      setSaveMsg(tr('Gespeichert!', 'Saved!'))
      await onSaved()
      return true
    } catch (err) {
      setSaveMsg(`${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`)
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
      if (needsFirstAdmin && (firstAdminUser.trim().length < 2 || firstAdminPass.trim().length < MIN_PASSWORD_LEN)) {
        setSaveMsg(
          tr(
            `Fehler: Bitte Benutzername (min. 2 Zeichen) & Passwort (min. ${MIN_PASSWORD_LEN} Zeichen) für das erste Fahrer-Konto angeben.`,
            `Error: Please enter a username (min. 2 chars) & password (min. ${MIN_PASSWORD_LEN} chars) for the first driver account.`
          )
        )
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
      setSaveMsg(tr('Zugangs-Einstellungen gespeichert!', 'Access settings saved!'))
      await onSaved()
      return true
    } catch (err) {
      setSaveMsg(`${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`)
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
          ? `${tr('Fehler', 'Error')}: ${updated.error}`
          : updated.enabled
            ? tr('GT7 Direkt-UDP gespeichert & sofort aktiv!', 'GT7 Direct UDP saved & active immediately!')
            : tr('GT7 Direkt-UDP deaktiviert (SimHub-Modus aktiv).', 'GT7 Direct UDP disabled (SimHub mode active).')
      )
      await onSaved()
      return !updated.error
    } catch (err) {
      setSaveMsg(`${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`)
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
        <div className="px-3.5 sm:px-5 py-3 border-b border-carbon-700 flex flex-wrap items-center justify-between gap-2 bg-carbon-950/60">
          <div className="min-w-0">
            <h3 className="text-sm font-bold text-slate-100">
              {tr('Einstellungen — KI, Boxenfunk, SimHub & Zugang', 'Settings — AI, Pit Radio, SimHub & Access')}
            </h3>
            <p className="text-[11px] text-slate-400">
              {expertMode
                ? tr(
                    'Expertenmodus aktiv — alle erweiterten Modelle, Endpunkte, Ports & Kataloge sichtbar.',
                    'Expert Mode active — all advanced models, endpoints, ports & catalogs visible.'
                  )
                : tr(
                    'Basic-Ansicht — Modelle & Ports sind optimal vorbelegt (Expertenmodus oben umschaltbar).',
                    'Basic view — models & ports use optimal defaults (toggle Expert Mode anytime).'
                  )}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              role="switch"
              aria-checked={expertMode}
              onClick={toggleExpertMode}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition ${
                expertMode
                  ? 'bg-cyan-500/20 text-cyan-200 border-cyan-400/70'
                  : 'bg-carbon-800 text-slate-300 border-carbon-600 hover:border-cyan-400/60 hover:text-slate-100'
              }`}
              title={tr(
                'Erweiterte Modelle, Endpunkte, Ports und Katalog-Optionen ein- oder ausblenden',
                'Show or hide advanced models, endpoints, ports, and catalog options'
              )}
            >
              <SlidersHorizontal className="w-3.5 h-3.5 shrink-0" />
              <span>{tr('Experte', 'Expert')}</span>
              <span
                className={`w-6 h-3.5 rounded-full p-0.5 flex items-center transition ${
                  expertMode ? 'bg-cyan-400 justify-end' : 'bg-carbon-700 justify-start'
                }`}
              >
                <span className="w-2.5 h-2.5 rounded-full bg-carbon-950 block" />
              </span>
            </button>
            <button onClick={onClose} className="text-slate-400 hover:text-slate-200 p-1.5">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Tabs (horizontally scrollable on narrow smartphones) */}
        <div className="px-3 sm:px-5 pt-2 border-b border-carbon-700 flex items-center gap-1 sm:gap-2 bg-carbon-900 overflow-x-auto">
          {[
            { id: 'llm' as const, label: tr('KI-API & Modell', 'AI API & Model'), icon: Cpu },
            { id: 'radio' as const, label: tr('Stimme & Boxenfunk', 'Voice & Pit Radio'), icon: Radio },
            { id: 'simhub' as const, label: 'SimHub & GT7', icon: Activity },
            { id: 'auth' as const, label: tr('Zugang & Beobachter', 'Access & Spectators'), icon: Shield },
            { id: 'about' as const, label: tr('Über', 'About'), icon: Info },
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
              {(() => {
                const isLocalAiDocker =
                  cfg.ai_provider === 'openai_compatible' &&
                  /^https?:\/\/(127\.0\.0\.1|localhost|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|ollama|llama-cpp)/i.test(
                    cfg.ai_base_url.trim()
                  )
                return (
                  <>
                    <div>
                      <label className="block text-slate-400 font-semibold mb-1.5">
                        {tr('Anbieter / Protokoll', 'Provider / Protocol')}
                      </label>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        {[
                          {
                            id: 'gemini' as const,
                            active: cfg.ai_provider === 'gemini',
                            title: 'Google Gemini API',
                            sub: tr('Standard (empfohlen)', 'Default (recommended)'),
                            onClick: () =>
                              setCfg({
                                ...cfg,
                                ai_provider: 'gemini',
                                ai_model: 'gemini-3.8-flash',
                                ai_base_url: '',
                              }),
                          },
                          {
                            id: 'local_docker' as const,
                            active: isLocalAiDocker,
                            title: tr('Lokale KI (Docker)', 'Local AI (Docker)'),
                            sub: tr('gemma3:4b · Intel/AMD/NVIDIA · kein Key', 'gemma3:4b · Intel/AMD/NVIDIA · no key'),
                            onClick: () =>
                              setCfg({
                                ...cfg,
                                ai_provider: 'openai_compatible',
                                ai_model: 'gemma3:4b',
                                ai_base_url: 'http://127.0.0.1:11435/v1',
                              }),
                          },
                          {
                            id: 'openai_compatible' as const,
                            active: cfg.ai_provider === 'openai_compatible' && !isLocalAiDocker,
                            title: tr('OpenAI-kompatibel', 'OpenAI-compatible'),
                            sub: 'OpenAI, OpenRouter, Groq, Custom',
                            onClick: () =>
                              setCfg({
                                ...cfg,
                                ai_provider: 'openai_compatible',
                                ai_model: cfg.ai_model === 'gemma3:4b' || cfg.ai_model.startsWith('gemini-') ? 'gpt-4o-mini' : cfg.ai_model,
                                ai_base_url:
                                  !cfg.ai_base_url || isLocalAiDocker
                                    ? 'https://api.openai.com/v1'
                                    : cfg.ai_base_url,
                              }),
                          },
                        ].map((p) => (
                          <button
                            key={p.id}
                            type="button"
                            onClick={p.onClick}
                            className={`p-2.5 rounded-lg border text-left transition ${
                              p.active
                                ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                                : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                            }`}
                          >
                            <div className="font-semibold">{p.title}</div>
                            <div className="text-[10px] text-slate-400 mt-0.5">{p.sub}</div>
                          </button>
                        ))}
                      </div>
                    </div>

                    {isLocalAiDocker ? (
                      <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <span className="text-slate-300 font-semibold">
                            {tr('Lokaler KI-Server aktiv (kein API-Key erforderlich)', 'Local AI server active (no API key required)')}
                          </span>
                          <code className="text-[10px] text-cyan-300 font-mono">
                            {cfg.ai_base_url} · {cfg.ai_model}
                          </code>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {[
                            { label: 'llama.cpp Intel/AMD/NVIDIA (:11435)', url: 'http://127.0.0.1:11435/v1', model: 'gemma3:4b' },
                            { label: 'Ollama (:11434)', url: 'http://127.0.0.1:11434/v1', model: 'gemma3:4b' },
                            { label: 'LM Studio (:1234)', url: 'http://127.0.0.1:1234/v1', model: 'gemma3:4b' },
                          ].map((p) => (
                            <button
                              key={p.label}
                              type="button"
                              onClick={() =>
                                setCfg({
                                  ...cfg,
                                  ai_base_url: p.url,
                                  ai_model: p.model,
                                })
                              }
                              className={`px-2.5 py-1 rounded-md border text-[11px] transition ${
                                cfg.ai_base_url === p.url
                                  ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100 font-semibold'
                                  : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                              }`}
                            >
                              {p.label}
                            </button>
                          ))}
                        </div>
                        <div className="text-[10px] text-slate-400 leading-relaxed">
                          {tr(
                            'Dockhand / Compose Profile: ',
                            'Dockhand / Compose profiles: '
                          )}
                          <code className="text-slate-200 font-mono">COMPOSE_PROFILES=local-ai-intel</code>{' '}
                          (Intel SYCL) ·{' '}
                          <code className="text-slate-200 font-mono">local-ai-vulkan</code>{' '}
                          (AMD/Intel Vulkan) ·{' '}
                          <code className="text-slate-200 font-mono">local-ai-nvidia</code>{' '}
                          (NVIDIA CUDA) ·{' '}
                          <code className="text-slate-200 font-mono">local-ai</code> (Ollama)
                        </div>
                      </div>
                    ) : (
                      <div className={`grid grid-cols-1 ${expertMode ? 'md:grid-cols-2' : ''} gap-3`}>
                        <div>
                          <label className="block text-slate-400 font-semibold mb-1">
                            {tr('API-Key / Token', 'API Key / Token')}{' '}
                            {cfg.ai_api_key_set && (
                              <span className="text-emerald-400 font-normal">({cfg.ai_api_key_preview})</span>
                            )}
                          </label>
                          <input
                            type="password"
                            name="llm_api_token"
                            autoComplete="new-password"
                            value={tokenInput}
                            onChange={(e) => setTokenInput(e.target.value)}
                            placeholder={
                              cfg.ai_api_key_set
                                ? tr('Leer lassen um aktuellen Key zu behalten', 'Leave empty to keep current key')
                                : 'AIzaSy... / sk-...'
                            }
                            className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                          />
                          {!expertMode && (
                            <div className="mt-1.5 text-[11px] text-slate-400 flex flex-wrap items-center justify-between gap-1">
                              <span>
                                {tr('Aktives Standard-Modell:', 'Active default model:')}{' '}
                                <code className="text-cyan-300 font-mono">{cfg.ai_model}</code>
                              </span>
                              <span className="text-[10px] text-slate-500">
                                {tr('Modell/Endpunkt im Expertenmodus anpassbar', 'Customize model/endpoint in Expert Mode')}
                              </span>
                            </div>
                          )}
                        </div>

                        {expertMode && (
                          <div>
                            <label className="block text-slate-400 font-semibold mb-1">{tr('Modell-Name', 'Model Name')}</label>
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
                        )}
                      </div>
                    )}

                    {expertMode && isLocalAiDocker && (
                      <div>
                        <label className="block text-slate-400 font-semibold mb-1">{tr('Modell-Name', 'Model Name')}</label>
                        <input
                          type="text"
                          value={cfg.ai_model}
                          onChange={(e) => setCfg({ ...cfg, ai_model: e.target.value })}
                          className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                        />
                        <div className="flex flex-wrap gap-1 mt-1.5">
                          {OPENAI_LLM_PRESETS.map((m) => (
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
                    )}
                  </>
                )
              })()}

              {expertMode && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="md:col-span-2">
                    <label className="block text-slate-400 font-semibold mb-1">
                      {tr('Endpunkt / Base URL', 'Endpoint / Base URL')}{' '}
                      {cfg.ai_provider === 'gemini'
                        ? tr('(optional, leer = Google Standard)', '(optional, empty = Google default)')
                        : ''}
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
                        <option value="v1beta">{tr('v1beta (empfohlen)', 'v1beta (recommended)')}</option>
                        <option value="v1">v1</option>
                      </select>
                    </div>
                  )}
                </div>
              )}

              {/* Car Garage Image Generation Settings (Expert Mode) */}
              {expertMode && (
                <div className="pt-3 border-t border-carbon-800 space-y-2">
                  <div className="font-semibold text-slate-200">
                    {tr('KI-Fahrzeug-Garage (Autobilder, 1× lokal gecacht)', 'AI Car Garage (Showroom photos, cached locally once)')}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 items-start">
                    <div>
                      <label className="block text-slate-400 font-semibold mb-1">
                        {tr('Bild-Modell (Gemini / Imagen)', 'Image Model (Gemini / Imagen)')}
                      </label>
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
                          {tr('Fehlende Fahrzeugbilder automatisch erzeugen', 'Auto-generate missing car images')}
                          <span className="block text-[10px] text-slate-500">
                            {tr(
                              'Jedes Fahrzeug wird nur einmalig im Showroom-Stil erzeugt und dauerhaft lokal gespeichert.',
                              'Each car is rendered once in showroom style and cached permanently on disk.'
                            )}
                          </span>
                        </span>
                      </label>
                    </div>
                  </div>
                </div>
              )}

              {/* Connection Test */}
              <div className="pt-2 border-t border-carbon-800 flex items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={handleTestLLM}
                  disabled={testingLLM}
                  className="px-3 py-1.5 rounded-lg bg-carbon-800 border border-cyan-500/40 text-cyan-300 font-semibold hover:bg-cyan-500/15 disabled:opacity-40 transition"
                >
                  {testingLLM ? tr('Teste Verbindung...', 'Testing connection...') : tr('KI-Verbindung testen', 'Test AI Connection')}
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
              {/* Language Selector (UI, AI Coach & Pit Radio) */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">
                  {tr('Sprache (Dashboard, KI-Coach & Boxenfunk)', 'Language (Dashboard, AI Coach & Pit Radio)')}
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'en' as Language, title: 'English (EN)', sub: 'UI, Diagnostics, AI Coach & Pit Radio' },
                    { id: 'de' as Language, title: 'Deutsch (DE)', sub: 'UI, Diagnosen, KI-Coach & Boxenfunk' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => {
                        setCfg({
                          ...cfg,
                          language: opt.id,
                          tts_voice_name: defaultVoiceFor(
                            cfg.tts_provider,
                            cfg.tts_voice_gender,
                            opt.id,
                            cfg.tts_voice_name
                          ),
                        })
                        setLang(opt.id)
                      }}
                      className={`p-2.5 rounded-lg border text-left transition ${
                        (cfg.language || lang) === opt.id
                          ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                          : 'bg-carbon-800 border-carbon-700 text-slate-300 hover:border-carbon-600'
                      }`}
                    >
                      <div className="font-semibold">{opt.title}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">{opt.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              {/* TTS Engine Selection (always visible so users can switch off Google rate limits!) */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">
                  {tr('Sprachausgabe (TTS-Engine)', 'Voice Synthesis (TTS Engine)')}
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {[
                    {
                      id: 'google_cloud_tts' as const,
                      title: 'Google Cloud TTS (Chirp 3 HD)',
                      sub: tr(
                        '1 Mio. Zeichen/Monat frei, kein 100/Tag-Limit',
                        '1M chars/month free, no 100/day cap'
                      ),
                    },
                    {
                      id: 'gemini' as const,
                      title: 'Google Gemini Cloud',
                      sub: tr(
                        'AI Studio (automatischer Offline-Fallback bei Limit)',
                        'AI Studio (auto offline fallback on limit)'
                      ),
                    },
                    {
                      id: 'local_piper' as const,
                      title: tr('Lokal (Piper · Offline)', 'Local (Piper · Offline)'),
                      sub: tr('Kein API-Key, kein Rate-Limit (CPU)', 'No API key, zero rate limits (CPU)'),
                    },
                    {
                      id: 'openai_compatible' as const,
                      title: tr('OpenAI-kompatibel', 'OpenAI-compatible'),
                      sub: tr('Kokoro (GPU) / OpenedAI / Cloud', 'Kokoro (GPU) / OpenedAI / Cloud'),
                    },
                  ].map((eng) => {
                    const active = cfg.tts_provider === eng.id
                    return (
                      <button
                        key={eng.id}
                        type="button"
                        onClick={() =>
                          setCfg({
                            ...cfg,
                            tts_provider: eng.id,
                            tts_model:
                              eng.id === 'gemini'
                                ? 'gemini-3.8-flash-lite-tts'
                                : eng.id === 'google_cloud_tts'
                                  ? 'chirp3-hd'
                                  : eng.id === 'local_piper'
                                    ? 'piper-onnx'
                                    : cfg.tts_model === 'piper-onnx' ||
                                        cfg.tts_model === 'chirp3-hd' ||
                                        cfg.tts_model.startsWith('gemini-')
                                      ? 'tts-1'
                                      : cfg.tts_model,
                            tts_voice_name: defaultVoiceFor(
                              eng.id,
                              cfg.tts_voice_gender,
                              cfg.language,
                              cfg.tts_voice_name
                            ),
                          })
                        }
                        className={`p-2.5 rounded-lg border text-left transition ${
                          active
                            ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        }`}
                      >
                        <div className="font-semibold">{eng.title}</div>
                        <div className="text-[10px] text-slate-400 mt-0.5">{eng.sub}</div>
                      </button>
                    )
                  })}
                </div>

                {/* Read-only setup hint for Google Cloud TTS */}
                {cfg.tts_provider === 'google_cloud_tts' && (
                  <div className="mt-2 px-3 py-2 rounded-lg bg-carbon-950 border border-carbon-800 text-[11px] text-slate-300">
                    {tr(
                      'Nutzt deinen Google-API-Key (bei eingeschränkten Google-Cloud-Keys: bitte im Expertenmodus einen separaten TTS-Token hinterlegen, da Gemini API & Cloud TTS nicht auf einem eingeschränkten Key kombinierbar sind). Voraussetzung: „Cloud Text-to-Speech API“ im Projekt aktiviert. Bei Fehler greift automatisch lokales Piper als Fallback.',
                      'Uses your Google API key (for restricted Google Cloud keys: enter a separate TTS token in Expert Mode, as Gemini API & Cloud TTS cannot share one restricted key). Prerequisite: enable "Cloud Text-to-Speech API" in your Google Cloud project. Automatically falls back to local Piper on error.'
                    )}
                  </div>
                )}

                {/* Flat read-only Piper status bar */}
                {cfg.tts_provider === 'local_piper' && localTtsStatus && (
                  <div className="mt-2 px-3 py-2 rounded-lg bg-carbon-950 border border-carbon-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`w-2 h-2 rounded-full shrink-0 ${
                          localTtsStatus.status === 'ready' || localTtsStatus.status === 'loaded'
                            ? 'bg-emerald-400'
                            : localTtsStatus.status === 'downloading' || localTtsStatus.status === 'not_downloaded'
                              ? 'bg-amber-400'
                              : 'bg-rose-400'
                        }`}
                      />
                      <span className="text-slate-300 truncate">
                        <strong className="font-mono text-slate-100">{localTtsStatus.voice}</strong>
                        {' · '}
                        {localTtsStatus.status === 'loaded'
                          ? tr('Im RAM geladen & aktiv (entlädt nach 5 Min Leerlauf)', 'Loaded in RAM (auto-unloads after 5m idle)')
                          : localTtsStatus.status === 'ready'
                            ? tr('Bereit auf Disk (lädt bei Bedarf in <1 s)', 'Ready on disk (loads on demand in <1s)')
                            : localTtsStatus.status === 'downloading'
                              ? tr('Lädt Stimme herunter (~40 MB)…', 'Downloading voice (~40 MB)…')
                              : localTtsStatus.status === 'not_downloaded'
                                ? tr('Noch nicht geladen (~40 MB einmalig)', 'Not downloaded yet (~40 MB once)')
                                : localTtsStatus.status === 'unavailable'
                                  ? tr('piper-tts Paket nicht installiert', 'piper-tts package not installed')
                                  : `${tr('Fehler', 'Error')}: ${localTtsStatus.last_error}`}
                      </span>
                    </div>
                    {!localTtsStatus.downloaded && localTtsStatus.available && (
                      <button
                        type="button"
                        onClick={handleDownloadLocalTts}
                        disabled={downloadingLocalTts || localTtsStatus.downloading}
                        className="px-2.5 py-1 rounded-md bg-carbon-800 border border-carbon-600 text-slate-100 hover:border-cyan-400/70 disabled:opacity-50 font-semibold transition shrink-0"
                      >
                        {downloadingLocalTts || localTtsStatus.downloading
                          ? tr('Lädt…', 'Downloading…')
                          : tr('Stimme jetzt laden', 'Download voice now')}
                      </button>
                    )}
                  </div>
                )}

                {/* Quick presets for self-hosted OpenAI-compatible TTS containers (e.g. GPU Kokoro) */}
                {cfg.tts_provider === 'openai_compatible' && (
                  <div className="mt-2 p-2.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2">
                    <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                      {tr('Lokale TTS-Server Presets (kein API-Key nötig)', 'Local TTS Server Presets (no API key required)')}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {[
                        { label: 'Kokoro FastAPI (GPU/CPU)', url: 'http://localhost:8880/v1', model: 'kokoro', voice: 'af_sky' },
                        { label: 'OpenedAI-Speech', url: 'http://localhost:8000/v1', model: 'tts-1', voice: 'onyx' },
                        { label: 'LocalAI', url: 'http://localhost:8080/v1', model: 'tts-1', voice: 'onyx' },
                      ].map((p) => (
                        <button
                          key={p.label}
                          type="button"
                          onClick={() =>
                            setCfg({
                              ...cfg,
                              tts_base_url: p.url,
                              tts_model: p.model,
                              tts_voice_name: cfg.tts_voice_gender === 'custom' ? p.voice : cfg.tts_voice_name,
                            })
                          }
                          className="px-2.5 py-1 rounded-md bg-carbon-800 border border-carbon-600 text-[11px] text-slate-200 hover:border-cyan-400/70 transition"
                        >
                          {p.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Gender / Consistent Voice Selection */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">
                  {tr(
                    'Renningenieur-Stimme (fest fixiert für konstanten Klang)',
                    'Race Engineer Voice (locked for consistent tone)'
                  )}
                </label>
                <div className={`grid ${expertMode || cfg.tts_voice_gender === 'custom' ? 'grid-cols-3' : 'grid-cols-2'} gap-2`}>
                  {[
                    {
                      id: 'male' as const,
                      title: tr('Mann', 'Male'),
                      sub:
                        cfg.tts_provider === 'gemini'
                          ? tr('Charon (ruhig, tief)', 'Charon (calm, deep)')
                          : cfg.tts_provider === 'google_cloud_tts'
                            ? cfg.language === 'de'
                              ? 'de-DE-Chirp3-HD-Charon'
                              : 'en-US-Chirp3-HD-Charon'
                            : cfg.tts_provider === 'local_piper'
                              ? cfg.language === 'de'
                                ? 'Thorsten (DE · medium)'
                                : 'Joe (EN · medium)'
                              : 'onyx',
                      voice: defaultVoiceFor(cfg.tts_provider, 'male', cfg.language, cfg.tts_voice_name),
                    },
                    {
                      id: 'female' as const,
                      title: tr('Frau', 'Female'),
                      sub:
                        cfg.tts_provider === 'gemini'
                          ? tr('Kore (klar, bestimmt)', 'Kore (clear, crisp)')
                          : cfg.tts_provider === 'google_cloud_tts'
                            ? cfg.language === 'de'
                              ? 'de-DE-Chirp3-HD-Kore'
                              : 'en-US-Chirp3-HD-Kore'
                            : cfg.tts_provider === 'local_piper'
                              ? cfg.language === 'de'
                                ? 'Kerstin (DE · medium)'
                                : 'Kristin (EN · medium)'
                              : 'nova',
                      voice: defaultVoiceFor(cfg.tts_provider, 'female', cfg.language, cfg.tts_voice_name),
                    },
                    ...(expertMode || cfg.tts_voice_gender === 'custom'
                      ? [
                          {
                            id: 'custom' as const,
                            title: tr('Eigene Voice-ID', 'Custom Voice ID'),
                            sub: tr('Frei wählbar', 'Custom name'),
                            voice: cfg.tts_voice_name,
                          },
                        ]
                      : []),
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
                      placeholder={tr('z.B. Charon, Kore, Fenrir, Puck, Aoede', 'e.g. Charon, Kore, Fenrir, Puck, Aoede')}
                      className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                    />
                  </div>
                )}
              </div>

              {/* Speech Rate Tuning (Local Piper) */}
              {cfg.tts_provider === 'local_piper' && (
                <div>
                  <label className="block text-slate-400 font-semibold mb-1.5">
                    {tr('Sprechtempo (Piper Boxenfunk-Dynamik)', 'Speech Tempo (Piper Pit Radio Pace)')}
                  </label>
                  <div className="grid grid-cols-3 gap-2">
                    {[
                      {
                        id: 'normal' as const,
                        title: tr('Normal (1.0×)', 'Normal (1.0×)'),
                        sub: tr('Ruhiges Standard-Tempo', 'Calm default pace'),
                      },
                      {
                        id: 'brisk' as const,
                        title: tr('Zackig (1.15×)', 'Brisk (1.15×)'),
                        sub: tr('Empfohlen für Boxenfunk', 'Recommended for pit radio'),
                      },
                      {
                        id: 'fast' as const,
                        title: tr('Schnell (1.25×)', 'Fast (1.25×)'),
                        sub: tr('Sehr kurze Ansagen', 'Very punchy calls'),
                      },
                    ].map((sp) => (
                      <button
                        key={sp.id}
                        type="button"
                        onClick={() => setCfg({ ...cfg, tts_speech_rate: sp.id })}
                        className={`p-2.5 rounded-lg border text-left transition ${
                          (cfg.tts_speech_rate || 'brisk') === sp.id
                            ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                            : 'bg-carbon-800 border-carbon-600 text-slate-200 hover:border-cyan-400/70'
                        }`}
                      >
                        <div className="font-semibold">{sp.title}</div>
                        <div className="text-[10px] text-slate-400 mt-0.5">{sp.sub}</div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Pit Radio Sound Effect Preset */}
              <div>
                <label className="block text-slate-400 font-semibold mb-1.5">
                  {tr('Boxenfunk-Klang (Audio-Effekt)', 'Pit Radio Sound (Audio DSP)')}
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: 'off' as const, title: tr('Aus (Klar)', 'Off (Clean)'), sub: tr('Saubere Studio-Stimme', 'Clean studio voice') },
                    {
                      id: 'gt3' as const,
                      title: tr('GT3 Boxenfunk', 'GT3 Pit Radio'),
                      sub: tr('Bandpass, Funk-Druck & leichtes Rauschen', 'Bandpass, compression & subtle static'),
                    },
                    {
                      id: 'heavy' as const,
                      title: tr('Stark / Endurance', 'Heavy / Endurance'),
                      sub: tr('Enges Funkband, kräftiger Funk-Grit', 'Narrow radio band, punchy grit'),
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
                  {tr(
                    'Funk-Startton & Roger-Beep mit Squelch-Klick aktivieren',
                    'Enable radio start-chirp & closing roger-beep with squelch'
                  )}
                </label>
              </div>

              {/* TTS Endpoint & Model Details (Expert Mode — only for Cloud / OpenAI-compatible) */}
              {expertMode && cfg.tts_provider !== 'local_piper' && (
                <>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-carbon-800">
                    <div>
                      <label className="block text-slate-400 font-semibold mb-1">{tr('TTS-Modell', 'TTS Model')}</label>
                      <input
                        type="text"
                        value={cfg.tts_model}
                        onChange={(e) => setCfg({ ...cfg, tts_model: e.target.value })}
                        className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100"
                      />
                      {cfg.tts_provider !== 'google_cloud_tts' && (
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
                      )}
                    </div>

                    <div>
                      <label className="block text-slate-400 font-semibold mb-1">
                        {tr('Optionaler TTS-Endpunkt (leer = LLM-Endpunkt)', 'Optional TTS Endpoint (empty = LLM endpoint)')}
                      </label>
                      <input
                        type="url"
                        name="tts_custom_endpoint"
                        autoComplete="off"
                        value={cfg.tts_base_url}
                        onChange={(e) => setCfg({ ...cfg, tts_base_url: e.target.value })}
                        placeholder="Optional (https://...)"
                        className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-slate-100"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div>
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <label className="block text-slate-400 font-semibold">
                          {tr('Optionaler TTS-Token (leer = LLM-Token)', 'Optional TTS Token (empty = LLM token)')}
                        </label>
                        {cfg.tts_custom_api_key_set && (
                          <span className="text-[10px] font-semibold text-amber-300">
                            {tr('Eigener Token aktiv', 'Custom token active')}
                          </span>
                        )}
                      </div>
                      <input
                        type="password"
                        name="tts_custom_token"
                        autoComplete="new-password"
                        value={ttsTokenInput}
                        onChange={(e) => setTtsTokenInput(e.target.value)}
                        placeholder={
                          cfg.tts_custom_api_key_set
                            ? tr('•••••••• (gespeichert)', '•••••••• (saved)')
                            : 'Optional'
                        }
                        className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-1.5 font-mono text-slate-100"
                      />
                      {cfg.tts_custom_api_key_set && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={async () => {
                            setSaving(true)
                            setSaveMsg(null)
                            try {
                              const updated = await api.updateAISettings({ clear_tts_api_key: true })
                              setCfg(updated)
                              setTtsTokenInput('')
                              setSaveMsg(
                                tr(
                                  'Eigener TTS-Token entfernt — LLM-Token wird genutzt.',
                                  'Custom TTS token cleared — using LLM token.'
                                )
                              )
                              await onSaved()
                            } catch (err) {
                              setSaveMsg(
                                `${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`
                              )
                            } finally {
                              setSaving(false)
                            }
                          }}
                          className="mt-1.5 px-2.5 py-1 rounded-md bg-carbon-800 border border-carbon-600 text-[11px] font-semibold text-slate-100 hover:border-cyan-400/70 disabled:opacity-40 transition"
                        >
                          {tr('Zurücksetzen (LLM-Token nutzen)', 'Reset (use LLM token)')}
                        </button>
                      )}
                    </div>
                  </div>
                </>
              )}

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
                    {testingRadio
                      ? tr('Erzeuge Funkspruch...', 'Synthesizing radio test...')
                      : tr('Boxenfunk-Probe anhören', 'Play Pit Radio Sample')}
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
                        {tr('Gran Turismo 7 — Direkter PlayStation-Empfang & UDP-Relay', 'Gran Turismo 7 — Direct PlayStation Receiver & UDP Relay')}
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        {tr(
                          'PlayStation als Single Source of Truth (echtes Pause-Flag, 60 Hz, Lenkwinkel) mit optionaler 1:1-Weiterleitung.',
                          'PlayStation as Single Source of Truth (true pause flag, 60 Hz, steering angle) with optional 1:1 relay.'
                        )}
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
                        ? tr('PORT-FEHLER', 'PORT ERROR')
                        : gt7Udp.connected
                          ? `LIVE • ${gt7Udp.packets_per_sec} Hz`
                          : gt7Udp.enabled && gt7Udp.listening
                            ? tr(`WARTE AUF PS5 (Port ${gt7Udp.listen_port})`, `WAITING FOR PS5 (Port ${gt7Udp.listen_port})`)
                            : tr('AUS', 'OFF')}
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
                      <strong className="block">{tr('Nativen GT7 UDP-Empfang aktivieren', 'Enable Native GT7 Direct UDP')}</strong>
                      <span className="text-[11px] text-slate-400">
                        {tr(
                          'Während aktiv, wird GT7-Telemetrie von SimHub (Port 20777) automatisch ignoriert — ACC/iRacing/LMU & Lenkrad-Tasten bleiben unberührt.',
                          'While enabled, GT7 telemetry from SimHub (port 20777) is ignored automatically — ACC/iRacing/LMU & wheel buttons stay active.'
                        )}
                      </span>
                    </span>
                  </label>

                  {/* PlayStation & Receiver Ports (Ports only in Expert Mode) */}
                  <div
                    className={`grid grid-cols-1 ${expertMode ? 'sm:grid-cols-2 md:grid-cols-4' : ''} gap-2.5 transition ${
                      gt7Udp.enabled ? '' : 'opacity-50'
                    }`}
                  >
                    <div className={expertMode ? 'sm:col-span-2 md:col-span-2' : ''}>
                      <label className="block text-slate-400 font-semibold mb-1">
                        {tr('PlayStation IP-Adresse', 'PlayStation IP Address')}
                      </label>
                      <input
                        type="text"
                        value={gt7Udp.playstation_ip}
                        onChange={(e) => {
                          setGt7UdpDirty(true)
                          setGt7Udp({ ...gt7Udp, playstation_ip: e.target.value })
                        }}
                        placeholder={tr('z. B. 192.168.178.42 (leer = passiv)', 'e.g. 192.168.178.42 (empty = passive)')}
                        className="w-full bg-carbon-900 border border-carbon-700 rounded-lg px-2.5 py-1.5 font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
                      />
                    </div>
                    {expertMode && (
                      <>
                        <div>
                          <label className="block text-slate-400 font-semibold mb-1">
                            {tr('PS Heartbeat-Port', 'PS Heartbeat Port')}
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
                            {tr('Empfangs-Port (Lokal)', 'Listen Port (Local)')}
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
                      </>
                    )}
                  </div>

                  {/* Packet Type selector (Expert Mode) */}
                  {expertMode && (
                    <div className={gt7Udp.enabled ? '' : 'opacity-50'}>
                      <label className="block text-slate-400 font-semibold mb-1">
                        {tr('GT7 Telemetrie-Pakettyp', 'GT7 Telemetry Packet Type')}
                      </label>
                      <div className="grid grid-cols-3 gap-2">
                        {[
                          { id: 'A' as const, title: tr('Typ A (296 B)', 'Type A (296 B)'), sub: tr('Standard & max. kompatibel', 'Standard & max compatible') },
                          { id: 'B' as const, title: tr('Typ B (316 B)', 'Type B (316 B)'), sub: tr('+ Lenkwinkel & Motion', '+ Steering & motion') },
                          { id: '~' as const, title: tr('Typ ~ (344 B)', 'Type ~ (344 B)'), sub: tr('Erweitert (GT7 neu)', 'Extended (latest GT7)') },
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
                  )}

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
                        <strong className="block">
                          {tr('UDP-Durchleitung aktivieren (1:1 Relay an SimHub / 3rd-Party)', 'Enable UDP Relay (1:1 forwarding to SimHub / 3rd-party)')}
                        </strong>
                        <span className="text-[11px] text-slate-400">
                          {tr(
                            'Leitet jedes verschlüsselte Rohpaket unverändert weiter — ideal für SimHub Bass-Shaker & Dashes.',
                            'Forwards every raw encrypted packet unchanged — ideal for SimHub bass shakers & dashboards.'
                          )}
                        </span>
                      </span>
                    </label>

                    {gt7Udp.forward_enabled && (
                      <div className={`grid grid-cols-1 ${expertMode ? 'sm:grid-cols-3' : ''} gap-2.5 pl-6`}>
                        <div className={expertMode ? 'sm:col-span-2' : ''}>
                          <label className="block text-slate-400 font-semibold mb-1">
                            {tr('Weiterleitungs-Ziel (IP / Host)', 'Relay Target (IP / Host)')}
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
                        {expertMode && (
                          <div>
                            <label className="block text-slate-400 font-semibold mb-1">
                              {tr('Weiterleitungs-Port', 'Relay Port')}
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
                        )}
                      </div>
                    )}
                  </div>

                  {/* Live Diagnostics Readout (Display Well) */}
                  {gt7Udp.enabled && (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">{tr('Empfang (PS5)', 'Input (PS5)')}</span>
                        <span className={gt7Udp.connected ? 'text-emerald-400 font-bold' : 'text-slate-400'}>
                          {gt7Udp.packets_per_sec} Hz ({gt7Udp.last_packet_size || 0} B)
                        </span>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">1:1 Relay</span>
                        <span className={gt7Udp.forward_enabled && gt7Udp.connected ? 'text-emerald-400 font-bold' : 'text-slate-400'}>
                          {gt7Udp.forward_enabled ? `${gt7Udp.forwarded_per_sec} Hz` : tr('Aus', 'Off')}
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
                              ? tr('Pausiert', 'Paused')
                              : gt7Udp.is_loading
                                ? tr('Lädt...', 'Loading...')
                                : gt7Udp.car_on_track
                                  ? tr('Auf Strecke', 'On Track')
                                  : tr('Menü', 'Menu')}
                        </span>
                      </div>
                      <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                        <span className="text-slate-500 block font-sans text-[10px]">{tr('Pakete gesamt', 'Total Packets')}</span>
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
                    {lang === 'de' ? (
                      <>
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
                      </>
                    ) : (
                      <>
                        <strong className="text-slate-200">Two flexible setups supported:</strong>
                        <br />
                        1) <strong>Coach direct to PS5 (recommended):</strong> Enter PlayStation IP, Listen Port{' '}
                        <code className="text-cyan-300">33740</code>, Relay ON to{' '}
                        <code className="text-cyan-300">127.0.0.1:33741</code> — then set SimHub&apos;s GT7 telemetry port to{' '}
                        <code className="text-cyan-300">33741</code>.
                        <br />
                        2) <strong>Via SimHub UDP forwarding:</strong> Let SimHub receive directly from PS5 and forward to e.g. port{' '}
                        <code className="text-cyan-300">33741</code> — then set Listen Port <code className="text-cyan-300">33741</code>,
                        leave PlayStation IP empty, and keep Relay OFF.
                      </>
                    )}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800">
                  <div className="text-[10px] uppercase text-slate-400">{tr('Plugin-DLL in SimHub', 'Plugin DLL in SimHub')}</div>
                  <div
                    className={`mt-1 font-bold flex items-center gap-1.5 ${
                      live?.plugin_installed ? 'text-emerald-400' : 'text-amber-300'
                    }`}
                  >
                    {live?.plugin_installed ? (
                      <>
                        <CheckCircle2 className="w-4 h-4" /> {tr('Installiert in SimHub', 'Installed in SimHub')}
                      </>
                    ) : (
                      <>
                        <XCircle className="w-4 h-4" /> {tr('Noch nicht in SimHub kopiert', 'Not installed locally (or Docker mode)')}
                      </>
                    )}
                  </div>
                </div>

                <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-800">
                  <div className="text-[10px] uppercase text-slate-400">{tr('Aktiver Telemetrie-Stream', 'Active Telemetry Stream')}</div>
                  <div
                    className={`mt-1 font-bold font-mono tabular-nums ${
                      live?.simhub_connected ? 'text-emerald-400' : 'text-slate-400'
                    }`}
                  >
                    {live?.simhub_connected
                      ? `LIVE • ${live.packets_per_sec} Hz (${live.total_packets_received} ${tr('Pakete', 'pkts')})`
                      : tr(
                          `Wartet auf Pakete (${live?.total_packets_received ?? 0} gesamt)`,
                          `Waiting for packets (${live?.total_packets_received ?? 0} total)`
                        )}
                  </div>
                </div>
              </div>

              {live?.simhub_connected && (
                <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 grid grid-cols-4 gap-2 font-mono tabular-nums text-[11px]">
                  <div>
                    <span className="text-slate-400 block">{tr('Spiel', 'Sim')}</span>
                    {live.game}
                  </div>
                  <div>
                    <span className="text-slate-400 block">Speed</span>
                    {live.speed_kmh} km/h
                  </div>
                  <div>
                    <span className="text-slate-400 block">{tr('Gas / Bremse', 'Throttle / Brake')}</span>
                    {live.throttle}% / {live.brake}%
                  </div>
                  <div>
                    <span className="text-slate-400 block">{tr('Runde / Pos', 'Lap / Pos')}</span>
                    #{live.current_lap} ({live.track_pos_pct}%)
                  </div>
                </div>
              )}

              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2 text-slate-300 leading-relaxed">
                <div className="font-semibold text-slate-100">
                  {tr('So prüfst du das C#-Plugin in 30 Sekunden:', 'Verify the SimHub C# Plugin in 30 seconds:')}
                </div>
                {lang === 'de' ? (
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
                ) : (
                  <ol className="list-decimal list-inside space-y-1 text-[11px] text-slate-300">
                    <li>
                      Run <code className="text-cyan-300">install_simhub_plugin.bat</code> (or{' '}
                      <code className="text-cyan-300">simhub-plugin\build_and_install.ps1 -Install</code>) as Administrator.
                    </li>
                    <li>
                      Restart <strong>SimHub</strong> and enable <strong>&quot;AI Racing Coach Bridge&quot;</strong> under{' '}
                      <strong>Settings → Plugins</strong>.
                    </li>
                    <li>
                      Start a session (ACC / iRacing / LMU / GT7) <em>or</em> click <strong>Replay → Play</strong> in SimHub —
                      status above immediately switches to <strong>LIVE (~60 Hz)</strong>!
                    </li>
                  </ol>
                )}
              </div>

              {/* Gran Turismo 7 & Official Track Catalog Auto-Updaters (Expert Mode) */}
              {expertMode && (
                <>
              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan-400" />
                    <div>
                      <div className="font-semibold text-slate-100">
                        {tr('Gran Turismo 7 Datenbank (Autos & Strecken)', 'Gran Turismo 7 Database (Cars & Tracks)')}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {tr(
                          `Prüft automatisch alle ${gt7Catalog?.auto_refresh_days ?? 7} Tage im Hintergrund • Quelle: gt7-datalogger (MIT)`,
                          `Auto-checks every ${gt7Catalog?.auto_refresh_days ?? 7} days in background • Source: gt7-datalogger (MIT)`
                        )}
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
                              ? tr(
                                  ` (${res.backfilled_sessions} Session(s) nachbenannt)`,
                                  ` (${res.backfilled_sessions} session(s) updated)`
                                )
                              : ''),
                        })
                        if (res.backfilled_sessions > 0) {
                          await onSaved()
                        }
                      } catch (err) {
                        setGt7Msg({
                          ok: false,
                          text: `${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`,
                        })
                      } finally {
                        setRefreshingGt7(false)
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 text-slate-100 border border-carbon-600 text-xs font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${refreshingGt7 ? 'animate-spin' : ''}`} />
                    {refreshingGt7 ? tr('Aktualisiere...', 'Updating...') : tr('Jetzt aktualisieren', 'Refresh Now')}
                  </button>
                </div>

                {gt7Catalog && (
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('GT7 Fahrzeuge', 'GT7 Cars')}</span>
                      <span className="text-cyan-300 font-bold">{gt7Catalog.cars_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('Strecken-Layouts', 'Track Layouts')}</span>
                      <span className="text-cyan-300 font-bold">{gt7Catalog.tracks_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('Letztes Update', 'Last Updated')}</span>
                      <span className="text-slate-300">
                        {gt7Catalog.last_updated_utc
                          ? new Date(gt7Catalog.last_updated_utc).toLocaleDateString(locale)
                          : tr('Mitgeliefert', 'Bundled')}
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
                        {tr(
                          'Offizielle Strecken- & Kurvendaten (ACC / iRacing / LMU / GT7)',
                          'Official Track & Corner Data (ACC / iRacing / LMU / GT7)'
                        )}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {tr(
                          'Exakte Kurvennummern, Namen & Sektoren • Quelle: Lovely Sim Racing (CC BY-NC-SA 4.0)',
                          'Exact corner numbers, names & sectors • Source: Lovely Sim Racing (CC BY-NC-SA 4.0)'
                        )}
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
                          text: `${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`,
                        })
                      } finally {
                        setRefreshingTracks(false)
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 text-slate-100 border border-carbon-600 text-xs font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${refreshingTracks ? 'animate-spin' : ''}`} />
                    {refreshingTracks ? tr('Aktualisiere...', 'Updating...') : tr('Katalog aktualisieren', 'Refresh Catalog')}
                  </button>
                </div>

                {trackCatalog && (
                  <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('Bekannte Layouts', 'Known Layouts')}</span>
                      <span className="text-cyan-300 font-bold">{trackCatalog.manifest_tracks_count || 'On-Demand'}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('Lokal gecacht', 'Cached Locally')}</span>
                      <span className="text-cyan-300 font-bold">{trackCatalog.cached_tracks_count}</span>
                    </div>
                    <div className="px-2.5 py-1.5 rounded bg-carbon-900 border border-carbon-800">
                      <span className="text-slate-500 block font-sans text-[10px]">{tr('Letztes Update', 'Last Updated')}</span>
                      <span className="text-slate-300">
                        {trackCatalog.last_updated_utc
                          ? new Date(trackCatalog.last_updated_utc).toLocaleDateString(locale)
                          : tr('Automatisch', 'Automatic')}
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
                </>
              )}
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
                  <div className="font-semibold text-slate-100">
                    {tr('Zugriffsschutz im Netzwerk (LAN)', 'Network Access Control (LAN)')}
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed mt-0.5">
                    {tr(
                      'Schützt Einstellungen, Sessions und kostenpflichtige KI-Aufrufe vor fremden Geräten im Netzwerk. Zuschauer (z. B. Freunde oder Spotter) können optional im Nur-Lesen-Modus zusehen.',
                      'Protects settings, sessions, and paid AI calls from other devices on your network. Spectators (friends or spotters) can optionally view in read-only mode.'
                    )}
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
                      <strong className="block">{tr('Login-Schutz aktivieren', 'Enable Login Protection')}</strong>
                      <span className="text-[11px] text-slate-400">
                        {tr(
                          'Nur angemeldete Fahrer / Admins dürfen Änderungen vornehmen oder KI-Funktionen auslösen.',
                          'Only signed-in Drivers / Admins can edit settings or trigger AI calls.'
                        )}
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
                      <strong className="block">
                        {tr('Beobachter ohne Passwort zulassen (Nur-Lesen)', 'Allow public spectators without password (Read-Only)')}
                      </strong>
                      <span className="text-[11px] text-slate-400">
                        {tr(
                          'Andere Geräte im LAN sehen Live-Telemetrie & Pitwall ohne Login, können aber nichts verändern.',
                          'Other devices on the LAN can watch live telemetry & pitwall without signing in, but cannot modify anything.'
                        )}
                      </span>
                    </span>
                  </label>
                </div>

                {/* Only shown during very first setup when NO driver/admin account exists yet */}
                {authInfo.auth_enabled && !hasDriverAccount && (
                  <div className="p-3 rounded-lg bg-cyan-500/10 border border-cyan-500/35 space-y-2">
                    <div className="text-[11px] font-bold text-cyan-200">
                      {tr(
                        'Erstes Fahrer-/Admin-Konto anlegen (für Login-Schutz erforderlich)',
                        'Create initial Driver / Admin account (required for login protection)'
                      )}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      <div>
                        <label className="block text-slate-300 font-semibold mb-1">{tr('Benutzername', 'Username')}</label>
                        <input
                          type="text"
                          value={firstAdminUser}
                          onChange={(e) => setFirstAdminUser(e.target.value)}
                          placeholder={tr('z. B. christian', 'e.g. alex')}
                          className="w-full bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                        />
                      </div>
                      <div>
                        <label className="block text-slate-300 font-semibold mb-1">
                          {tr(`Passwort (min. ${MIN_PASSWORD_LEN} Zeichen)`, `Password (min. ${MIN_PASSWORD_LEN} chars)`)}
                        </label>
                        <input
                          type="password"
                          value={firstAdminPass}
                          onChange={(e) => setFirstAdminPass(e.target.value)}
                          placeholder={tr('Passwort festlegen', 'Set password')}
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
                    {tr(`Benutzerkonten (${authInfo.users.length})`, `User Accounts (${authInfo.users.length})`)}
                  </div>
                  {authMsg && (
                    <span className={`text-[11px] ${authMsg.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {authMsg.text}
                    </span>
                  )}
                </div>

                {authInfo.users.length === 0 ? (
                  <div className="text-[11px] text-slate-500 py-1">
                    {tr(
                      'Noch keine Konten angelegt. Unten kannst du Fahrer- oder Beobachter-Konten anlegen.',
                      'No accounts yet. Create Driver or Spectator accounts below.'
                    )}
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
                                {u.role === 'driver'
                                  ? tr('FAHRER / ADMIN', 'DRIVER / ADMIN')
                                  : tr('BEOBACHTER', 'SPECTATOR')}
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
                                title={tr(`Benutzernamen von ${u.username} ändern`, `Rename ${u.username}`)}
                              >
                                <Pencil className="w-3 h-3" />
                                {tr('Umbenennen', 'Rename')}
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
                                title={tr(`Passwort für ${u.username} ändern`, `Change password for ${u.username}`)}
                              >
                                <KeyRound className="w-3 h-3" />
                                {tr('Passwort', 'Password')}
                              </button>
                              <button
                                type="button"
                                disabled={isLastProtectedDriver}
                                onClick={async () => {
                                  setAuthMsg(null)
                                  try {
                                    const updated = await api.authDeleteUser(u.username)
                                    setAuthInfo(updated)
                                    setAuthMsg({
                                      ok: true,
                                      text: tr(`Konto „${u.username}“ gelöscht.`, `Account "${u.username}" deleted.`),
                                    })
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
                                    ? tr(
                                        'Letztes Fahrer-/Admin-Konto kann bei aktivem Login-Schutz nicht gelöscht werden',
                                        'Cannot delete the last Driver/Admin account while login protection is active'
                                      )
                                    : tr(`Konto ${u.username} löschen`, `Delete account ${u.username}`)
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
                                placeholder={tr(
                                  `Neuer Name für ${u.username} (min. 2 Zeichen)`,
                                  `New username for ${u.username} (min. 2 chars)`
                                )}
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
                                      text: tr(
                                        `„${u.username}“ umbenannt zu „${nextName}“ (Sessions übernommen).`,
                                        `Renamed "${u.username}" to "${nextName}" (sessions migrated).`
                                      ),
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
                                {tr('Übernehmen', 'Apply')}
                              </button>
                            </div>
                          )}

                          {isEditingPass && (
                            <div className="flex items-center gap-2 pl-2">
                              <input
                                type="password"
                                value={editingPassValue}
                                onChange={(e) => setEditingPassValue(e.target.value)}
                                placeholder={tr(
                                  `Neues Passwort für ${u.username} (min. ${MIN_PASSWORD_LEN} Zeichen)`,
                                  `New password for ${u.username} (min. ${MIN_PASSWORD_LEN} chars)`
                                )}
                                className="flex-1 min-w-0 bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100 focus:outline-none focus:border-cyan-400"
                              />
                              <button
                                type="button"
                                disabled={editingPassValue.trim().length < MIN_PASSWORD_LEN}
                                onClick={async () => {
                                  setAuthMsg(null)
                                  try {
                                    const updated = await api.authCreateUser(u.username, editingPassValue.trim(), u.role)
                                    setAuthInfo(updated)
                                    setEditingPassUser(null)
                                    setEditingPassValue('')
                                    setAuthMsg({
                                      ok: true,
                                      text: tr(`Passwort für „${u.username}“ geändert.`, `Password updated for "${u.username}".`),
                                    })
                                  } catch (err) {
                                    setAuthMsg({
                                      ok: false,
                                      text: err instanceof Error ? err.message : String(err),
                                    })
                                  }
                                }}
                                className="px-3 py-1.5 rounded bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition shrink-0"
                              >
                                {tr('Übernehmen', 'Apply')}
                              </button>
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                )}

                <div className="pt-2.5 border-t border-carbon-800 space-y-1.5">
                  <div className="text-[11px] font-semibold text-slate-400">
                    {tr('Neues Konto hinzufügen', 'Add New Account')}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                    <input
                      type="text"
                      value={newUserName}
                      onChange={(e) => setNewUserName(e.target.value)}
                      placeholder={tr('Name (z. B. spotter)', 'Name (e.g. spotter)')}
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                    <input
                      type="password"
                      value={newUserPass}
                      onChange={(e) => setNewUserPass(e.target.value)}
                      placeholder={tr(`Passwort (min. ${MIN_PASSWORD_LEN} Z.)`, `Password (min. ${MIN_PASSWORD_LEN} chars)`)}
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    />
                    <select
                      value={newUserRole}
                      onChange={(e) => setNewUserRole(e.target.value as 'spectator' | 'driver')}
                      className="bg-carbon-900 border border-carbon-700 rounded px-2.5 py-1.5 text-slate-100"
                    >
                      <option value="spectator">{tr('Beobachter', 'Spectator')}</option>
                      <option value="driver">{tr('Fahrer / Admin', 'Driver / Admin')}</option>
                    </select>
                    <button
                      type="button"
                      disabled={newUserName.trim().length < 2 || newUserPass.trim().length < MIN_PASSWORD_LEN}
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
                          setAuthMsg({ ok: true, text: tr('Konto angelegt!', 'Account created!') })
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
                      {tr('Hinzufügen', 'Add')}
                    </button>
                  </div>
                </div>
              </div>

              {/* Support & Diagnostics Export (always visible in Basic & Expert mode) */}
              <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-100">
                      {tr('Support & Diagnose-Paket (.zip)', 'Support & Diagnostic Bundle (.zip)')}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {tr(
                        'Exportiert letzte Session, Rennfunk-Protokoll & aktuelle Logs für Fehlerberichte (GitHub Issues).',
                        'Exports latest session, race radio log & recent backend logs for troubleshooting (GitHub Issues).'
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={downloadingDiag}
                    onClick={async () => {
                      setDownloadingDiag(true)
                      setDiagMsg(null)
                      try {
                        const filename = await api.downloadDiagnosticBundle({
                          includeTraces: diagIncludeTraces,
                        })
                        setDiagMsg({
                          ok: true,
                          text: tr(`Heruntergeladen: ${filename}`, `Downloaded: ${filename}`),
                        })
                      } catch (err) {
                        setDiagMsg({
                          ok: false,
                          text: err instanceof Error ? err.message : String(err),
                        })
                      } finally {
                        setDownloadingDiag(false)
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-100 font-semibold hover:border-cyan-400/70 disabled:opacity-40 transition shrink-0"
                  >
                    <Download className="w-3.5 h-3.5 text-cyan-400" />
                    {downloadingDiag
                      ? tr('Erstelle ZIP...', 'Building ZIP...')
                      : tr('Diagnose-Paket (.zip)', 'Download Diagnostic (.zip)')}
                  </button>
                </div>

                <label className="flex items-center gap-2 cursor-pointer text-[11px] text-slate-300">
                  <input
                    type="checkbox"
                    checked={diagIncludeTraces}
                    onChange={(e) => setDiagIncludeTraces(e.target.checked)}
                    className="rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                  />
                  {tr(
                    'Telemetrie-Traces der letzten Session einschließen (.parquet, max. 15 Runden)',
                    'Include telemetry traces of latest session (.parquet, up to 15 laps)'
                  )}
                </label>

                <div className="text-[11px] text-emerald-300/90">
                  {tr(
                    'Datenschutz: Alle API-Keys, Passwörter, Login-Tokens und LAN-IPs werden automatisch entfernt.',
                    'Privacy: All API keys, passwords, login tokens, and LAN IPs are automatically redacted.'
                  )}
                </div>

                {diagMsg && (
                  <div
                    className={`text-[11px] ${diagMsg.ok ? 'text-emerald-400' : 'text-rose-400'}`}
                  >
                    {diagMsg.text}
                  </div>
                )}
              </div>

              {/* Expert Mode: Re-open Setup Wizard shortcut */}
              {expertMode && onOpenSetupWizard && (
                <div className="p-3 rounded-lg bg-carbon-950 border border-carbon-700 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-100">
                      {tr('Einrichtungs-Assistent (Setup Wizard)', 'Initial Setup Wizard')}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {tr(
                        'Öffnet den 3-Schritte-Assistenten erneut (Fahrer, KI-Key & Installationsvariante).',
                        'Re-open the 3-step guided setup (Driver, AI key & installation variant).'
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      onClose()
                      onOpenSetupWizard()
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-100 font-semibold hover:border-cyan-400/70 transition"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                    {tr('Assistent öffnen', 'Open Wizard')}
                  </button>
                </div>
              )}
            </div>
            )
          })()}

          {tab === 'about' && (() => {
            const buildNum = (import.meta.env.VITE_BUILD_NUMBER || '').trim()
            const gitSha = (import.meta.env.VITE_GIT_SHA || '').trim()
            const buildTime = (import.meta.env.VITE_BUILD_TIME || '').trim()
            const repoUrl = 'https://github.com/faade21/sim-racing-coach'
            const credits = [
              {
                name: 'Lovely Sim Racing — lovely-track-data',
                license: 'CC BY-NC-SA 4.0',
                desc: tr(
                  'Offizielle FIA-Kurvennummern, Kurvennamen, Geraden & Sektor-Splits (optional zur Laufzeit geladen, nicht gebündelt).',
                  'Official FIA turn numbers, corner names, straights & sector splits (optionally fetched at runtime, not bundled).'
                ),
                url: 'https://github.com/Lovely-Sim-Racing/lovely-track-data',
              },
              {
                name: 'gt7-datalogger (jbhoorasingh)',
                license: 'MIT',
                desc: tr(
                  'Gran Turismo 7 Fahrzeug- und Streckensignatur-Katalog sowie Telemetrie-Referenzen.',
                  'Gran Turismo 7 car & track signature catalog and telemetry references.'
                ),
                url: 'https://github.com/jbhoorasingh/gt7-datalogger',
              },
              {
                name: 'gt7info (ddm999)',
                license: 'MIT-0',
                desc: tr('Gran Turismo 7 Fahrzeug-Metadaten.', 'Gran Turismo 7 vehicle metadata.'),
                url: 'https://github.com/ddm999/gt7info',
              },
              {
                name: 'Piper TTS & rhasspy/piper-voices',
                license: 'GPL-3.0 / CC0',
                desc: tr(
                  'Lokale Offline-Sprachsynthese (ONNX) mit gemeinfreien deutschen & englischen Stimmen.',
                  'Local offline speech synthesis (ONNX) with public-domain German & English voices.'
                ),
                url: 'https://huggingface.co/rhasspy/piper-voices',
              },
              {
                name: 'SimHub (Wotever)',
                license: 'Plugin SDK',
                desc: tr(
                  'Lokale PC-Telemetrie-Brücke für ACC, iRacing, LMU & GT7 (keine SimHub-Binaries gebündelt).',
                  'Local PC telemetry bridge for ACC, iRacing, LMU & GT7 (no SimHub binaries bundled).'
                ),
                url: 'https://www.simhubdash.com/',
              },
            ]
            return (
              <div className="space-y-3">
                {/* Project & Version Card */}
                <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-bold text-slate-100">
                        AI Racing Sim Driver Coach &amp; Live Pitwall Strategist
                      </div>
                      <div className="text-[11px] font-mono text-cyan-300 mt-0.5">
                        v{pkg.version}
                        {buildNum ? ` · Build #${buildNum}` : ' · Local Dev'}
                        {gitSha ? ` · ${gitSha.slice(0, 7)}` : ''}
                      </div>
                      {buildTime && (
                        <div className="text-[10px] font-mono text-slate-500 mt-0.5">
                          {buildTime.replace('T', ' ').replace('Z', ' UTC')}
                        </div>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <a
                        href={repoUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-100 text-[11px] font-semibold hover:border-cyan-400/70 hover:text-cyan-200 transition"
                      >
                        GitHub
                        <ExternalLink className="w-3 h-3" />
                      </a>
                      <a
                        href={`${repoUrl}/blob/main/CHANGELOG.md`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-200 text-[11px] font-semibold hover:border-cyan-400/70 hover:text-cyan-200 transition"
                      >
                        Changelog
                        <ExternalLink className="w-3 h-3" />
                      </a>
                      <a
                        href={`${repoUrl}/issues`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-carbon-800 border border-carbon-600 text-slate-200 text-[11px] font-semibold hover:border-cyan-400/70 hover:text-cyan-200 transition"
                      >
                        Issues
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                  </div>
                </div>

                {/* Origin Story & Local-First */}
                <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    {tr('Urheber & Entstehung', 'Author & Background')}
                  </div>
                  <p className="text-xs text-slate-200 leading-relaxed">
                    {tr(
                      'Entstanden als Vater-Sohn-Hobbyprojekt für unser eigenes Sim-Rig (Gran Turismo 7 & SimHub) – praxiserprobt in echten Stints und Rennen. Alle Telemetriedaten, Runden, Einstellungen und Konten bleiben konsequent lokal auf deinem eigenen PC oder Homeserver (Local-First).',
                      'Started as a father-and-son hobby project for our home sim rig (Gran Turismo 7 & SimHub) — battle-tested in real stints and races. All telemetry laps, settings, and accounts stay strictly local on your own PC or homeserver (Local-First).'
                    )}
                  </p>
                </div>

                {/* License */}
                <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      {tr('Lizenz', 'License')}
                    </div>
                    <div className="flex items-center gap-2">
                      <a
                        href={`${repoUrl}/blob/main/LICENSE`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:underline"
                      >
                        LICENSE <ExternalLink className="w-3 h-3" />
                      </a>
                      <a
                        href={`${repoUrl}/blob/main/THIRD_PARTY_NOTICES.md`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:underline"
                      >
                        THIRD_PARTY_NOTICES.md <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {tr(
                      'Der Quellcode von sim-racing-coach steht unter der Apache License 2.0. Veröffentlichte Docker-Images und Laufzeitumgebungen mit integriertem piper-tts / espeak-ng werden als kombiniertes Werk unter GPL-3.0-or-later verteilt.',
                      'The sim-racing-coach source code is licensed under the Apache License 2.0. Published Docker images and runtimes bundling piper-tts / espeak-ng are distributed as a combined work under GPL-3.0-or-later.'
                    )}
                  </p>
                </div>

                {/* Acknowledgements & Third-Party Credits */}
                <div className="p-3.5 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    {tr('Danksagungen & Open-Source-Komponenten', 'Acknowledgements & Open-Source Credits')}
                  </div>
                  <div className="space-y-1.5">
                    {credits.map((c) => (
                      <div
                        key={c.name}
                        className="flex flex-wrap items-start justify-between gap-2 py-1.5 border-b border-carbon-800/80 last:border-b-0"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-semibold text-slate-100">{c.name}</span>
                            <span className="px-1.5 py-0.5 rounded bg-carbon-900 border border-carbon-700 text-[10px] font-mono text-slate-400">
                              {c.license}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-400 mt-0.5">{c.desc}</div>
                        </div>
                        <a
                          href={c.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:underline shrink-0"
                        >
                          {tr('Link', 'Link')}
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    ))}
                  </div>
                  <div className="pt-1 text-[10px] text-slate-500 leading-relaxed">
                    {tr(
                      'Weitere Kern-Bibliotheken: FastAPI, Uvicorn, Pydantic, NumPy, SciPy, Pandas, PyArrow, React, Apache ECharts, Tailwind CSS, Lucide Icons, Vite. Alle Markennamen (Gran Turismo 7, PlayStation, ACC, iRacing, LMU, SimHub, Google Gemini) gehören ihren jeweiligen Rechteinhabern.',
                      'Core libraries: FastAPI, Uvicorn, Pydantic, NumPy, SciPy, Pandas, PyArrow, React, Apache ECharts, Tailwind CSS, Lucide Icons, Vite. All trademarks (Gran Turismo 7, PlayStation, ACC, iRacing, LMU, SimHub, Google Gemini) belong to their respective owners.'
                    )}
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
              saveMsg?.startsWith('Fehler') || saveMsg?.startsWith('Error') ? 'text-rose-400' : 'text-emerald-400'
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
              {tr('Schließen', 'Close')}
            </button>
            {tab !== 'about' && (
              <button
                type="button"
                onClick={handleFooterSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 disabled:opacity-40 transition"
              >
                <Save className="w-3.5 h-3.5" />
                {saving ? tr('Speichert...', 'Saving...') : tr('Speichern', 'Save')}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
