import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { MESSAGES, type Language, type MessageKey } from './messages'

export type { Language, MessageKey }

const STORAGE_KEY = 'simcoach_language_v1'

export function detectBrowserLanguage(): Language {
  try {
    const langs = navigator.languages && navigator.languages.length > 0
      ? navigator.languages
      : [navigator.language || 'en']
    for (const item of langs) {
      if (/^de\b/i.test(String(item || ''))) {
        return 'de'
      }
      if (/^en\b/i.test(String(item || ''))) {
        return 'en'
      }
    }
  } catch {
    // ignore
  }
  return 'en'
}

export function getCurrentLanguage(): Language {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored === 'de' || stored === 'en') {
      return stored
    }
  } catch {
    // ignore
  }
  return detectBrowserLanguage()
}

export function hasStoredLanguage(): boolean {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return stored === 'de' || stored === 'en'
  } catch {
    return false
  }
}

export function persistLanguage(lang: Language): void {
  try {
    localStorage.setItem(STORAGE_KEY, lang)
  } catch {
    // ignore
  }
}

interface I18nContextValue {
  lang: Language
  isDe: boolean
  locale: 'de-DE' | 'en-US'
  setLang: (next: Language) => void
  t: (key: MessageKey, vars?: Record<string, string | number>) => string
  tr: (de: string, en: string) => string
}

const I18nContext = createContext<I18nContextValue | null>(null)

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Language>(() => getCurrentLanguage())

  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])

  const setLang = useCallback((next: Language) => {
    persistLanguage(next)
    setLangState(next)
    document.documentElement.lang = next
  }, [])

  const t = useCallback(
    (key: MessageKey, vars?: Record<string, string | number>): string => {
      let text: string = MESSAGES[lang][key] ?? MESSAGES.en[key] ?? key
      if (vars) {
        for (const [k, v] of Object.entries(vars)) {
          text = text.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v))
        }
      }
      return text
    },
    [lang]
  )

  const tr = useCallback((de: string, en: string) => (lang === 'de' ? de : en), [lang])

  const value = useMemo<I18nContextValue>(
    () => ({
      lang,
      isDe: lang === 'de',
      locale: lang === 'de' ? 'de-DE' : 'en-US',
      setLang,
      t,
      tr,
    }),
    [lang, setLang, t, tr]
  )

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext)
  if (!ctx) {
    throw new Error('useI18n must be used within an I18nProvider')
  }
  return ctx
}
