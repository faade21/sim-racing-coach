import React, { useState } from 'react'
import { Lock, LogIn, X } from 'lucide-react'
import { api } from '../api'

interface Props {
  mandatory?: boolean
  onClose?: () => void
  onLoggedIn: () => Promise<void>
}

const LAST_USER_KEY = 'simcoach_last_username_v1'

export const LoginModal: React.FC<Props> = ({ mandatory = false, onClose, onLoggedIn }) => {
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
      setError('Benutzername oder Passwort ungültig.')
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
              <h3 className="text-sm font-bold text-slate-100">Anmeldung</h3>
              <p className="text-[10px] text-slate-400">
                {mandatory ? 'Zugang erfordert Login' : 'Fahrer- / Admin-Modus freischalten'}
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
            <label className="block text-slate-400 font-semibold mb-1">Benutzername</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="z. B. christian"
              autoComplete="username"
              className="w-full bg-carbon-950 border border-carbon-700 rounded-lg px-3 py-2 text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-400"
              autoFocus
            />
          </div>
          <div>
            <label className="block text-slate-400 font-semibold mb-1">Passwort</label>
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
                Als Beobachter bleiben
              </button>
            )}
            <button
              type="submit"
              disabled={loading || !username.trim() || !password}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition"
            >
              <LogIn className="w-3.5 h-3.5" />
              {loading ? 'Prüft...' : 'Anmelden'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
