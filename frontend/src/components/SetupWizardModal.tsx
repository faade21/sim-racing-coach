import React, { useState } from 'react'
import {
  Check,
  Cpu,
  Gauge,
  Monitor,
  Server,
  Shield,
  X,
} from 'lucide-react'
import { api } from '../api'
import { useI18n, type Language } from '../i18n'
import type { AuthMeResponse } from '../types'

interface Props {
  allowClose?: boolean
  initialAuth?: AuthMeResponse | null
  onClose?: () => void
  onCompleted: () => Promise<void>
}

const MIN_PASSWORD_LEN = 5
const LAST_USER_KEY = 'simcoach_last_username_v1'

function isValidHostOrIp(val: string): boolean {
  const clean = val.trim()
  if (!clean) return false
  // Allow IPv4 or clean local hostname (e.g. 192.168.178.42 or ps5.local)
  if (/^(\d{1,3}\.){3}\d{1,3}$/.test(clean)) {
    return clean.split('.').every((oct) => Number(oct) >= 0 && Number(oct) <= 255)
  }
  return /^[a-zA-Z0-9][a-zA-Z0-9.-]{1,120}$/.test(clean)
}

export const SetupWizardModal: React.FC<Props> = ({
  allowClose = false,
  initialAuth = null,
  onClose,
  onCompleted,
}) => {
  const { lang, setLang, tr } = useI18n()
  const [step, setStep] = useState<1 | 2 | 3>(1)

  const [username, setUsername] = useState(initialAuth?.active_rig_driver || '')
  const [password, setPassword] = useState('')
  const [passwordConfirm, setPasswordConfirm] = useState('')
  const [enableLogin, setEnableLogin] = useState(true)
  const [allowSpectator, setAllowSpectator] = useState(true)

  const [aiProvider, setAiProvider] = useState<'gemini' | 'openai_compatible'>('gemini')
  const [aiToken, setAiToken] = useState('')

  const [installVariant, setInstallVariant] = useState<'local' | 'docker'>(
    initialAuth?.installation_variant || 'local'
  )
  const [gt7Direct, setGt7Direct] = useState(false)
  const [ps5Ip, setPs5Ip] = useState('')
  const [gt7Relay, setGt7Relay] = useState(false)
  const [relayTarget, setRelayTarget] = useState('')

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const hasExistingDriverAccount = Boolean(
    initialAuth?.users?.some((u) => u.role === 'driver' && u.username.toLowerCase() === username.trim().toLowerCase())
  )

  const validateStep1 = (): boolean => {
    const errs: Record<string, string> = {}
    if (username.trim().length < 2) {
      errs.username = tr(
        'Pflichtfeld: Bitte einen Fahrernamen (mind. 2 Zeichen) angeben.',
        'Required: Please enter a driver name (at least 2 characters).'
      )
    }
    if (enableLogin) {
      const pwNeeded = !hasExistingDriverAccount || password.length > 0 || passwordConfirm.length > 0
      if (pwNeeded) {
        if (password.trim().length < MIN_PASSWORD_LEN) {
          errs.password = tr(
            `Pflichtfeld: Passwort muss mindestens ${MIN_PASSWORD_LEN} Zeichen lang sein.`,
            `Required: Password must be at least ${MIN_PASSWORD_LEN} characters long.`
          )
        }
        if (password !== passwordConfirm) {
          errs.passwordConfirm = tr(
            'Die beiden Passwörter stimmen nicht überein.',
            'Passwords do not match.'
          )
        }
      }
    }
    setFieldErrors(errs)
    return Object.keys(errs).length === 0
  }

  const validateStep3 = (): boolean => {
    const errs: Record<string, string> = {}
    if (installVariant === 'docker' && gt7Direct) {
      if (!isValidHostOrIp(ps5Ip)) {
        errs.ps5Ip = tr(
          'Pflichtfeld bei GT7 Direkt-UDP: Bitte eine gültige PlayStation-IP (z. B. 192.168.178.42) angeben.',
          'Required for GT7 Direct UDP: Please enter a valid PlayStation IP (e.g. 192.168.178.42).'
        )
      }
      if (gt7Relay && !isValidHostOrIp(relayTarget)) {
        errs.relayTarget = tr(
          'Pflichtfeld bei aktivem Relay: Bitte die Gaming-PC IP-Adresse angeben.',
          'Required when Relay is enabled: Please enter your gaming PC IP address.'
        )
      }
    }
    setFieldErrors(errs)
    return Object.keys(errs).length === 0
  }

  const handleNext = () => {
    setSubmitError(null)
    if (step === 1) {
      if (!validateStep1()) return
      setStep(2)
      return
    }
    if (step === 2) {
      setFieldErrors({})
      setStep(3)
    }
  }

  const handleGotoStep = (target: 1 | 2 | 3) => {
    setSubmitError(null)
    if (target > 1 && step === 1 && !validateStep1()) return
    setFieldErrors({})
    setStep(target)
  }

  const handleFinish = async () => {
    setSubmitError(null)
    if (!validateStep1()) {
      setStep(1)
      return
    }
    if (!validateStep3()) {
      setStep(3)
      return
    }

    setSubmitting(true)
    try {
      const cleanUser = username.trim()
      await api.authFirstSetup({
        username: cleanUser,
        password: enableLogin ? password.trim() : '',
        auth_enabled: enableLogin,
        allow_public_spectator: allowSpectator,
        language: lang,
        ai_provider: aiProvider,
        ai_api_key: aiToken.trim(),
        installation_variant: installVariant,
        gt7_udp_enabled: installVariant === 'docker' && gt7Direct,
        gt7_playstation_ip: installVariant === 'docker' && gt7Direct ? ps5Ip.trim() : '',
        gt7_relay_enabled: installVariant === 'docker' && gt7Direct && gt7Relay,
        gt7_relay_target_host: installVariant === 'docker' && gt7Direct && gt7Relay ? relayTarget.trim() : '',
      })
      try {
        localStorage.setItem(LAST_USER_KEY, cleanUser)
      } catch {
        // ignore storage errors
      }
      await onCompleted()
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : String(err))
    } finally {
      setSubmitting(false)
    }
  }

  const steps: Array<{ num: 1 | 2 | 3; label: string }> = [
    { num: 1, label: tr('1. Fahrer-Konto', '1. Driver Account') },
    { num: 2, label: tr('2. KI-Coach', '2. AI Coach') },
    { num: 3, label: tr('3. Installation', '3. Installation') },
  ]

  return (
    <div className="fixed inset-0 bg-black/80 backdrop-blur-sm flex items-center justify-center z-50 p-3 sm:p-5">
      <div className="bg-carbon-900 border border-carbon-600 rounded-2xl w-full max-w-xl shadow-2xl overflow-hidden flex flex-col max-h-[94dvh]">
        {/* Header */}
        <div className="px-4 sm:px-5 py-4 border-b border-carbon-700 bg-carbon-950/80 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center shrink-0">
              <Gauge className="w-5 h-5 text-cyan-400" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm sm:text-base font-bold text-slate-100 truncate">
                {tr('Willkommen beim AI Racing Sim Coach', 'Welcome to AI Racing Sim Coach')}
              </h2>
              <p className="text-[11px] text-slate-400">
                {tr('Ersteinrichtung in 3 kurzen Schritten', 'Quick 3-step initial setup')}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {/* Live EN / DE Switcher */}
            <div className="inline-flex rounded-lg bg-carbon-800 border border-carbon-600 p-0.5">
              {(['en', 'de'] as Language[]).map((code) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => setLang(code)}
                  className={`px-2 py-1 rounded-md text-[11px] font-bold uppercase transition ${
                    lang === code
                      ? 'bg-cyan-500 text-carbon-950'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  {code}
                </button>
              ))}
            </div>
            {allowClose && onClose && (
              <button
                type="button"
                onClick={onClose}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100"
                title={tr('Schließen', 'Close')}
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        {/* Stepper */}
        <div className="px-4 sm:px-5 pt-3.5 pb-3 border-b border-carbon-800">
          <div className="grid grid-cols-3 gap-2">
            {steps.map((s) => {
              const active = step === s.num
              const done = step > s.num
              return (
                <button
                  key={s.num}
                  type="button"
                  onClick={() => handleGotoStep(s.num)}
                  className={`inline-flex items-center justify-center gap-1 px-2 py-2 rounded-lg border text-[11px] sm:text-xs text-center transition ${
                    active
                      ? 'border-cyan-400 bg-cyan-500/15 text-cyan-200 font-bold'
                      : done
                        ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300 font-semibold'
                        : 'border-carbon-800 bg-carbon-950 text-slate-500 hover:text-slate-300'
                  }`}
                >
                  {done && <Check className="w-3.5 h-3.5 shrink-0" />}
                  <span className="truncate">{s.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Body */}
        <div className="p-4 sm:p-5 overflow-y-auto space-y-4 text-xs flex-1">
          {submitError && (
            <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200 text-xs">
              {submitError}
            </div>
          )}

          {step === 1 && (
            <>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
                    <Shield className="w-4 h-4 text-cyan-400 shrink-0" />
                    {tr('Erstes Fahrer- & Admin-Konto anlegen', 'Create Primary Driver & Admin Account')}
                  </h3>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    {tr(
                      'Deine Sessions und Runden werden unter diesem Fahrernamen gespeichert.',
                      'Your sessions and laps will be recorded under this driver profile.'
                    )}
                  </p>
                </div>
                <span className="text-[10px] text-slate-500 shrink-0 pt-0.5">
                  <span className="text-rose-400 font-bold">*</span> {tr('Pflichtfeld', 'Required')}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="sm:col-span-2">
                  <label className="block text-slate-300 font-semibold mb-1">
                    {tr('Benutzername / Fahrername', 'Username / Driver Name')}{' '}
                    <span className="text-rose-400 font-bold">*</span>
                  </label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => {
                      setUsername(e.target.value)
                      if (fieldErrors.username) setFieldErrors({ ...fieldErrors, username: '' })
                    }}
                    placeholder={tr('z. B. Christian', 'e.g. Alex')}
                    autoComplete="username"
                    autoFocus
                    className={`w-full bg-carbon-950 border rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none ${
                      fieldErrors.username
                        ? 'border-rose-500 focus:border-rose-400'
                        : 'border-carbon-700 focus:border-cyan-400'
                    }`}
                  />
                  {fieldErrors.username && (
                    <div className="text-[11px] text-rose-400 mt-1">{fieldErrors.username}</div>
                  )}
                </div>

                {enableLogin && (
                  <>
                    <div>
                      <label className="block text-slate-300 font-semibold mb-1">
                        {tr(`Passwort (min. ${MIN_PASSWORD_LEN} Zeichen)`, `Password (min. ${MIN_PASSWORD_LEN} chars)`)}{' '}
                        {!hasExistingDriverAccount ? (
                          <span className="text-rose-400 font-bold">*</span>
                        ) : (
                          <span className="text-slate-500 font-normal">({tr('Optional', 'Optional')})</span>
                        )}
                      </label>
                      <input
                        type="password"
                        value={password}
                        onChange={(e) => {
                          setPassword(e.target.value)
                          if (fieldErrors.password) setFieldErrors({ ...fieldErrors, password: '' })
                        }}
                        placeholder={
                          hasExistingDriverAccount
                            ? tr('Leer = unverändert', 'Empty = keep current')
                            : tr(`Mind. ${MIN_PASSWORD_LEN} Zeichen`, `Min. ${MIN_PASSWORD_LEN} characters`)
                        }
                        autoComplete="new-password"
                        className={`w-full bg-carbon-950 border rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none ${
                          fieldErrors.password
                            ? 'border-rose-500 focus:border-rose-400'
                            : 'border-carbon-700 focus:border-cyan-400'
                        }`}
                      />
                      {fieldErrors.password && (
                        <div className="text-[11px] text-rose-400 mt-1">{fieldErrors.password}</div>
                      )}
                    </div>

                    <div>
                      <label className="block text-slate-300 font-semibold mb-1">
                        {tr('Passwort bestätigen', 'Confirm Password')}{' '}
                        {!hasExistingDriverAccount && <span className="text-rose-400 font-bold">*</span>}
                      </label>
                      <input
                        type="password"
                        value={passwordConfirm}
                        onChange={(e) => {
                          setPasswordConfirm(e.target.value)
                          if (fieldErrors.passwordConfirm) setFieldErrors({ ...fieldErrors, passwordConfirm: '' })
                        }}
                        placeholder={tr('Passwort wiederholen', 'Repeat password')}
                        autoComplete="new-password"
                        className={`w-full bg-carbon-950 border rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none ${
                          fieldErrors.passwordConfirm
                            ? 'border-rose-500 focus:border-rose-400'
                            : 'border-carbon-700 focus:border-cyan-400'
                        }`}
                      />
                      {fieldErrors.passwordConfirm && (
                        <div className="text-[11px] text-rose-400 mt-1">{fieldErrors.passwordConfirm}</div>
                      )}
                    </div>
                  </>
                )}
              </div>

              <div className="p-3.5 rounded-xl bg-carbon-950 border border-carbon-800 space-y-2.5">
                <label className="flex items-start gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={enableLogin}
                    onChange={(e) => {
                      setEnableLogin(e.target.checked)
                      setFieldErrors({})
                    }}
                    className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                  />
                  <span>
                    <strong className="text-slate-100 block">
                      {tr('Login-Schutz im Heimnetz aktivieren (empfohlen)', 'Enable LAN login protection (recommended)')}
                    </strong>
                    <span className="text-[11px] text-slate-400">
                      {tr(
                        'Schützt Einstellungen und KI-API-Aufrufe vor fremden Geräten im Netzwerk.',
                        'Protects settings and paid AI endpoints from other devices on your network.'
                      )}
                    </span>
                  </span>
                </label>

                {enableLogin && (
                  <label className="flex items-start gap-2.5 cursor-pointer pt-2 border-t border-carbon-800 pl-6">
                    <input
                      type="checkbox"
                      checked={allowSpectator}
                      onChange={(e) => setAllowSpectator(e.target.checked)}
                      className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                    />
                    <span>
                      <strong className="text-slate-200 block">
                        {tr('Beobachter-Modus ohne Login erlauben', 'Allow read-only spectator mode without login')}
                      </strong>
                      <span className="text-[11px] text-slate-400">
                        {tr(
                          'Tablets oder Freunde sehen Live-Telemetrie & Pitwall ohne Passwort, können aber nichts ändern.',
                          'Tablets or friends can view live telemetry & pitwall without a password, read-only.'
                        )}
                      </span>
                    </span>
                  </label>
                )}
              </div>
            </>
          )}

          {step === 2 && (
            <>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
                    <Cpu className="w-4 h-4 text-cyan-400 shrink-0" />
                    {tr('KI-Renningenieur & Boxenfunk verbinden', 'Connect AI Race Engineer & Pit Radio')}
                  </h3>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    {tr(
                      'Modell und Endpunkt sind optimal vorbelegt — im Expertenmodus später jederzeit anpassbar.',
                      'Optimal model and endpoint defaults are pre-filled — customizable later in Expert Mode.'
                    )}
                  </p>
                </div>
                <span className="px-2 py-0.5 rounded-full bg-carbon-800 border border-carbon-700 text-[10px] font-semibold text-slate-300 shrink-0">
                  {tr('Optional', 'Optional')}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setAiProvider('gemini')}
                  className={`p-3 rounded-xl border text-left transition ${
                    aiProvider === 'gemini'
                      ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                      : 'bg-carbon-800 border-carbon-600 text-slate-300 hover:border-cyan-400/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold">Google Gemini API</span>
                    <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[10px] font-semibold">
                      {tr('Empfohlen', 'Recommended')}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    {tr('LLM + Boxenfunk-Stimme (TTS) über einen API-Key', 'LLM + Pit Radio voice (TTS) with one API key')}
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => setAiProvider('openai_compatible')}
                  className={`p-3 rounded-xl border text-left transition ${
                    aiProvider === 'openai_compatible'
                      ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                      : 'bg-carbon-800 border-carbon-600 text-slate-300 hover:border-cyan-400/60'
                  }`}
                >
                  <div className="font-bold">{tr('OpenAI-kompatibel', 'OpenAI-compatible')}</div>
                  <div className="text-[11px] text-slate-400 mt-1">OpenAI, OpenRouter, Groq, Ollama</div>
                </button>
              </div>

              <div>
                <label className="block text-slate-300 font-semibold mb-1">
                  {tr('API-Key / Token', 'API Key / Token')}{' '}
                  <span className="text-slate-500 font-normal">
                    ({tr('Optional — auch später in Einstellungen ergänzbar', 'Optional — can be added later in Settings')})
                  </span>
                </label>
                <input
                  type="password"
                  value={aiToken}
                  onChange={(e) => setAiToken(e.target.value)}
                  placeholder={aiProvider === 'gemini' ? 'AIzaSy...' : 'sk-...'}
                  className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 font-mono text-sm text-slate-100 focus:outline-none focus:border-cyan-400"
                />
              </div>

              <div className="p-3 rounded-xl bg-carbon-950 border border-carbon-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-400">
                  {tr('Vorbelegtes Standard-Modell:', 'Pre-configured default model:')}
                </span>
                <span className="font-mono text-cyan-300 font-semibold">
                  {aiProvider === 'gemini' ? 'gemini-3.8-flash + Charon TTS' : 'gpt-4o-mini + tts-1'}
                </span>
              </div>
            </>
          )}

          {step === 3 && (
            <>
              <div>
                <h3 className="text-sm font-bold text-slate-100">
                  {tr('Wie läuft dein AI Racing Sim Coach?', 'How is AI Racing Sim Coach installed?')}
                </h3>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  {tr(
                    'Wähle deine Betriebsart per Umschalter — wir setzen direkt die passenden Defaults.',
                    'Choose your installation variant — we apply the matching telemetry defaults automatically.'
                  )}
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setInstallVariant('local')
                    setFieldErrors({})
                  }}
                  className={`p-3.5 rounded-xl border text-left transition ${
                    installVariant === 'local'
                      ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                      : 'bg-carbon-800 border-carbon-600 text-slate-300 hover:border-cyan-400/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold inline-flex items-center gap-1.5">
                      <Monitor className="w-4 h-4 text-cyan-400 shrink-0" />
                      {tr('Lokal (Windows PC)', 'Local (Windows PC)')}
                    </span>
                    {installVariant === 'local' && <span className="w-2.5 h-2.5 rounded-full bg-cyan-400 shrink-0" />}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    {tr(
                      'Direkt auf dem Gaming-PC gemeinsam mit SimHub (ACC, iRacing, LMU, GT7).',
                      'Directly on your gaming PC alongside SimHub (ACC, iRacing, LMU, GT7).'
                    )}
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setInstallVariant('docker')
                    setFieldErrors({})
                  }}
                  className={`p-3.5 rounded-xl border text-left transition ${
                    installVariant === 'docker'
                      ? 'bg-cyan-500/15 border-cyan-400 text-cyan-100'
                      : 'bg-carbon-800 border-carbon-600 text-slate-300 hover:border-cyan-400/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold inline-flex items-center gap-1.5">
                      <Server className="w-4 h-4 text-cyan-400 shrink-0" />
                      {tr('Homeserver / Docker', 'Homeserver / Docker')}
                    </span>
                    {installVariant === 'docker' && <span className="w-2.5 h-2.5 rounded-full bg-cyan-400 shrink-0" />}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    {tr(
                      '24/7 Container auf NAS/Server — ideal für GT7 Direkt-UDP & Tablet-PWA.',
                      '24/7 container on NAS/server — ideal for GT7 Direct UDP & tablet PWA.'
                    )}
                  </div>
                </button>
              </div>

              {installVariant === 'docker' ? (
                <div className="p-3.5 rounded-xl bg-carbon-950 border border-carbon-700 space-y-3">
                  <label className="flex items-start gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={gt7Direct}
                      onChange={(e) => {
                        setGt7Direct(e.target.checked)
                        setFieldErrors({})
                      }}
                      className="mt-0.5 rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                    />
                    <span>
                      <strong className="text-slate-100 block">
                        {tr('PlayStation GT7 Direkt-UDP direkt aktivieren', 'Enable PlayStation GT7 Direct UDP now')}{' '}
                        <span className="text-slate-500 font-normal">({tr('Optional', 'Optional')})</span>
                      </strong>
                      <span className="text-[11px] text-slate-400">
                        {tr(
                          'Empfängt 60 Hz Telemetrie direkt von der PS5 — läuft auch komplett ohne SimHub.',
                          'Receives 60 Hz telemetry straight from PS5 — works completely without SimHub.'
                        )}
                      </span>
                    </span>
                  </label>

                  {gt7Direct && (
                    <div className="space-y-2.5 pl-6">
                      <div>
                        <label className="block text-slate-300 font-semibold mb-1">
                          {tr('PlayStation IP-Adresse (LAN)', 'PlayStation IP Address (LAN)')}{' '}
                          <span className="text-rose-400 font-bold">*</span>
                        </label>
                        <input
                          type="text"
                          value={ps5Ip}
                          onChange={(e) => {
                            setPs5Ip(e.target.value)
                            if (fieldErrors.ps5Ip) setFieldErrors({ ...fieldErrors, ps5Ip: '' })
                          }}
                          placeholder="192.168.178.42"
                          className={`w-full bg-carbon-900 border rounded-lg px-3 py-1.5 font-mono text-slate-100 focus:outline-none ${
                            fieldErrors.ps5Ip
                              ? 'border-rose-500 focus:border-rose-400'
                              : 'border-carbon-700 focus:border-cyan-400'
                          }`}
                        />
                        {fieldErrors.ps5Ip && (
                          <div className="text-[11px] text-rose-400 mt-1">{fieldErrors.ps5Ip}</div>
                        )}
                      </div>

                      <label className="flex items-center gap-2 cursor-pointer text-slate-300">
                        <input
                          type="checkbox"
                          checked={gt7Relay}
                          onChange={(e) => {
                            setGt7Relay(e.target.checked)
                            if (!e.target.checked && fieldErrors.relayTarget) {
                              setFieldErrors({ ...fieldErrors, relayTarget: '' })
                            }
                          }}
                          className="rounded border-carbon-600 bg-carbon-900 text-cyan-400"
                        />
                        <span>
                          {tr(
                            '1:1 UDP-Relay an SimHub (Bass-Shaker / Dashes) weiterleiten',
                            'Forward 1:1 UDP relay to SimHub (bass shakers / dashes)'
                          )}{' '}
                          <span className="text-slate-500">({tr('Optional', 'Optional')})</span>
                        </span>
                      </label>

                      {gt7Relay && (
                        <div>
                          <label className="block text-slate-300 font-semibold mb-1">
                            {tr('Gaming-PC IP für SimHub-Relay', 'Gaming PC IP for SimHub Relay')}{' '}
                            <span className="text-rose-400 font-bold">*</span>
                          </label>
                          <input
                            type="text"
                            value={relayTarget}
                            onChange={(e) => {
                              setRelayTarget(e.target.value)
                              if (fieldErrors.relayTarget) setFieldErrors({ ...fieldErrors, relayTarget: '' })
                            }}
                            placeholder="192.168.178.20"
                            className={`w-full bg-carbon-900 border rounded-lg px-3 py-1.5 font-mono text-slate-100 focus:outline-none ${
                              fieldErrors.relayTarget
                                ? 'border-rose-500 focus:border-rose-400'
                                : 'border-carbon-700 focus:border-cyan-400'
                            }`}
                          />
                          {fieldErrors.relayTarget && (
                            <div className="text-[11px] text-rose-400 mt-1">{fieldErrors.relayTarget}</div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="text-[11px] text-slate-400 pt-2 border-t border-carbon-800">
                    {tr(
                      'Für PC-Sims (ACC/iRacing/LMU) einfach im SimHub-Plugin „Use Remote / Docker Server“ aktivieren und diese Server-IP eintragen.',
                      'For PC sims (ACC/iRacing/LMU), enable "Use Remote / Docker Server" in the SimHub plugin and enter this server IP.'
                    )}
                  </div>
                </div>
              ) : (
                <div className="p-3.5 rounded-xl bg-carbon-950 border border-carbon-700 space-y-1.5">
                  <div className="font-semibold text-slate-100">
                    {tr('Lokaler SimHub-Betrieb gewählt', 'Local SimHub mode selected')}
                  </div>
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    {tr(
                      'Führe einmalig install_simhub_plugin.bat als Administrator aus und aktiviere „AI Racing Coach Bridge“ in SimHub. GT7 Direkt-UDP kannst du jederzeit später unter Einstellungen → SimHub & GT7 einschalten.',
                      'Run install_simhub_plugin.bat once as Administrator and enable "AI Racing Coach Bridge" in SimHub. You can also enable GT7 Direct UDP anytime under Settings → SimHub & GT7.'
                    )}
                  </p>
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-4 sm:px-5 py-3.5 border-t border-carbon-700 bg-carbon-950/80 flex items-center justify-between gap-3">
          <button
            type="button"
            disabled={step === 1 || submitting}
            onClick={() => {
              setFieldErrors({})
              setSubmitError(null)
              if (step > 1) setStep((step - 1) as 1 | 2 | 3)
            }}
            className="px-3.5 py-2 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-200 hover:border-cyan-400/70 disabled:opacity-35 transition"
          >
            {tr('Zurück', 'Back')}
          </button>

          <div className="flex items-center gap-2">
            {step === 2 && !aiToken.trim() && (
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setAiToken('')
                  setStep(3)
                }}
                className="px-3 py-2 rounded-lg text-xs font-semibold bg-carbon-800 border border-carbon-600 text-slate-300 hover:border-cyan-400/70 transition"
              >
                {tr('Ohne KI starten', 'Start without AI')}
              </button>
            )}

            {step < 3 ? (
              <button
                type="button"
                onClick={handleNext}
                className="px-4 py-2 rounded-lg text-xs font-bold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 transition"
              >
                {tr('Weiter →', 'Continue →')}
              </button>
            ) : (
              <button
                type="button"
                disabled={submitting}
                onClick={handleFinish}
                className="px-4 py-2 rounded-lg text-xs font-bold bg-cyan-500 text-carbon-950 hover:bg-cyan-400 disabled:opacity-50 transition"
              >
                {submitting
                  ? tr('Speichert...', 'Saving...')
                  : tr('Einrichtung abschließen', 'Complete Setup')}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
