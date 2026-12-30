import React, { useState } from 'react'
import { HelpCircle, Lock, LogIn, Terminal, X } from 'lucide-react'
import { api } from '../api'
import { useI18n } from '../i18n'

interface Props {
  mandatory?: boolean
  onClose?: () => void
  onLoggedIn: () => Promise<void>
}

const LAST_USER_KEY = 'simcoach_last_username_v1'

export const LoginModal: React.FC<Props> = ({ mandatory = false, onClose, onLoggedIn }) => {
  const { tr } = useI18n()
  const [username, setUsername] = useState(() => {
    try {
      return localStorage.getItem(LAST_USER_KEY) || ''
    } catch {
      return ''
    }
  })
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showRecovery, setShowRecovery] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const cleanUser = username.trim()
    if (!cleanUser || !password) return
    setLoading(true)
    setError(null)
    try {
      await api.authLogin(cleanUser, password)
      try {
        localStorage.setItem(LAST_USER_KEY, cleanUser)
      } catch {
        // ignore storage errors
      }
      await onLoggedIn()
      onClose?.()
    } catch {
      setError(tr('Benutzername oder Passwort ungültig.', 'Invalid username or password.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/80 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-carbon-900 border border-carbon-600 rounded-xl w-full max-w-sm p-5 shadow-2xl">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-cyan-500/20 border border-cyan-500/40 flex items-center justify-center">
              <Lock className="w-4 h-4 text-cyan-300" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-100">{tr('Anmeldung', 'Sign In')}</h3>
              <p className="text-[10px] text-slate-400">
                {mandatory
                  ? tr('Zugang erfordert Login', 'Login required to access dashboard')
                  : tr('Fahrer- / Admin-Modus freischalten', 'Unlock Driver / Admin mode')}
              </p>
            </div>
          </div>
          {!mandatory && onClose && (
            <button onClick={onClose} className="text-slate-400 hover:text-slate-200 p-1">
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          <div>
            <label className="block text-slate-400 font-semibold mb-1">{tr('Benutzername', 'Username')}</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={tr('z. B. christian', 'e.g. alex')}
              autoComplete="username"
              className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
              autoFocus
            />
          </div>
          <div>
            <label className="block text-slate-400 font-semibold mb-1">{tr('Passwort', 'Password')}</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 text-slate-100 focus:outline-none focus:border-cyan-400"
            />
          </div>

          {error && <div className="text-rose-400 text-[11px]">{error}</div>}

          <div className="flex justify-end gap-2 pt-1">
            {!mandatory && onClose && (
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 rounded-lg bg-carbon-800 text-slate-300 hover:bg-carbon-700"
              >
                {tr('Als Beobachter bleiben', 'Stay as Spectator')}
              </button>
            )}
            <button
              type="submit"
              disabled={loading || !username.trim() || !password}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition"
            >
              <LogIn className="w-3.5 h-3.5" />
              {loading ? tr('Prüft...', 'Signing in...') : tr('Anmelden', 'Sign In')}
            </button>
          </div>

          <div className="pt-2 border-t border-carbon-800">
            <button
              type="button"
              onClick={() => setShowRecovery((v) => !v)}
              className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 hover:text-cyan-300 transition"
            >
              <HelpCircle className="w-3.5 h-3.5 shrink-0" />
              {tr('Passwort vergessen?', 'Forgot password?')}
            </button>

            {showRecovery && (
              <div className="mt-2 p-3 rounded-lg bg-carbon-950 border border-carbon-800 space-y-2 text-[11px] text-slate-300 leading-relaxed">
                <div className="flex items-center gap-1.5 font-semibold text-slate-100">
                  <Terminal className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                  {tr('Passwort sicher lokal zurücksetzen', 'Reset password securely on host')}
                </div>
                <p className="text-[10px] text-slate-400">
                  {tr(
                    'Aus Sicherheitsgründen können Passwörter nur mit direktem Server-/PC-Zugriff oder durch einen anderen angemeldeten Fahrer in den Einstellungen zurückgesetzt werden. Sessions und Runden bleiben erhalten:',
                    'For security, passwords can only be reset with direct host/container shell access (or by another signed-in driver in Settings). All sessions and laps are preserved:'
                  )}
                </p>
                <div className="space-y-1.5">
                  <div>
                    <div className="text-[10px] font-semibold text-slate-400">Docker / Homeserver:</div>
                    <code className="block mt-0.5 px-2 py-1 rounded bg-carbon-900 border border-carbon-800 font-mono text-[10px] text-cyan-300 break-all select-all">
                      docker exec -it sim-racing-coach python -m app.reset_password {username.trim() || '<username>'}
                    </code>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold text-slate-400">Windows (Lokal):</div>
                    <code className="block mt-0.5 px-2 py-1 rounded bg-carbon-900 border border-carbon-800 font-mono text-[10px] text-cyan-300 break-all select-all">
                      .\backend\.venv\Scripts\python.exe -m app.reset_password {username.trim() || '<username>'}
                    </code>
                  </div>
                  <div className="text-[10px] text-slate-500">
                    {tr(
                      'Alternativ mit --disable-auth den Login-Schutz vorübergehend deaktivieren.',
                      'Or pass --disable-auth to temporarily disable login protection.'
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </form>
      </div>
    </div>
  )
}
