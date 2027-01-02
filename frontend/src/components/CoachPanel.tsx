import React, { useRef, useState } from 'react'
import { Bot, PanelRightClose, Radio, RefreshCw, Send, Sparkles, Volume2 } from 'lucide-react'
import { api } from '../api'
import { useI18n } from '../i18n'
import { AuthAudio } from './AuthMedia'
import type { CoachDebriefResponse, LapComparisonResponse } from '../types'

interface Props {
  comparison: LapComparisonResponse
  debrief: CoachDebriefResponse | null
  loadingDebrief: boolean
  geminiConfigured: boolean
  canEdit: boolean
  onRefreshDebrief: (opts: { forceRefresh?: boolean; generateAudio?: boolean }) => Promise<void>
  onCollapse?: () => void
  fullWidth?: boolean
}

interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
}

const QUICK_QUESTIONS_DE = [
  'Was ist mein wichtigster Hebel für die nächste Runde?',
  'Wie kann ich mein Trail-Braking verbessern?',
  'Wie entwickeln sich meine Reifentemperaturen?',
]

const QUICK_QUESTIONS_EN = [
  'What is my biggest gain for the next lap?',
  'How can I improve my trail braking?',
  'How are my tyre temperatures developing?',
]

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g
  let lastIdx = 0
  let match: RegExpExecArray | null
  let key = 0

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIdx) {
      nodes.push(text.slice(lastIdx, match.index))
    }
    const token = match[0]
    if (token.startsWith('**') && token.endsWith('**')) {
      nodes.push(
        <strong key={key++} className="font-semibold text-slate-100">
          {token.slice(2, -2)}
        </strong>
      )
    } else if (token.startsWith('`') && token.endsWith('`')) {
      nodes.push(
        <code
          key={key++}
          className="px-1 py-0.5 rounded bg-carbon-800 border border-carbon-700 text-cyan-300 font-mono text-[11px]"
        >
          {token.slice(1, -1)}
        </code>
      )
    } else if (token.startsWith('*') && token.endsWith('*')) {
      nodes.push(
        <em key={key++} className="italic text-slate-200">
          {token.slice(1, -1)}
        </em>
      )
    }
    lastIdx = match.index + token.length
  }

  if (lastIdx < text.length) {
    nodes.push(text.slice(lastIdx))
  }
  return nodes
}

const MarkdownContent: React.FC<{ text: string }> = ({ text }) => {
  const lines = (text || '').replace(/\r\n/g, '\n').split('\n')
  const blocks: React.ReactNode[] = []
  let i = 0
  let key = 0

  while (i < lines.length) {
    const raw = lines[i]
    const trimmed = raw.trim()

    if (!trimmed) {
      i++
      continue
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
    if (headingMatch) {
      const level = headingMatch[1].length
      blocks.push(
        <h4
          key={key++}
          className={
            level <= 3
              ? 'text-xs font-semibold text-cyan-300 mt-2.5 first:mt-0 mb-1'
              : 'text-[11px] font-semibold text-slate-100 mt-2 first:mt-0 mb-0.5'
          }
        >
          {renderInlineMarkdown(headingMatch[2])}
        </h4>
      )
      i++
      continue
    }

    if (/^[-*•]\s+/.test(trimmed)) {
      const items: React.ReactNode[] = []
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        const itemText = lines[i].trim().replace(/^[-*•]\s+/, '')
        items.push(
          <li key={items.length} className="flex items-start gap-1.5">
            <span className="text-cyan-400 mt-1 shrink-0 text-[8px]">●</span>
            <span className="flex-1">{renderInlineMarkdown(itemText)}</span>
          </li>
        )
        i++
      }
      blocks.push(
        <ul key={key++} className="space-y-1 my-1">
          {items}
        </ul>
      )
      continue
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items: React.ReactNode[] = []
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const numMatch = lines[i].trim().match(/^(\d+)\.\s+(.+)$/)
        if (numMatch) {
          items.push(
            <li key={items.length} className="flex items-start gap-1.5">
              <span className="text-cyan-400 font-mono font-semibold shrink-0">{numMatch[1]}.</span>
              <span className="flex-1">{renderInlineMarkdown(numMatch[2])}</span>
            </li>
          )
        }
        i++
      }
      blocks.push(
        <ol key={key++} className="space-y-1 my-1">
          {items}
        </ol>
      )
      continue
    }

    const paraLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,4})\s+/.test(lines[i].trim()) &&
      !/^[-*•]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim())
    ) {
      paraLines.push(lines[i].trim())
      i++
    }
    blocks.push(
      <p key={key++} className="my-1 leading-relaxed">
        {renderInlineMarkdown(paraLines.join(' '))}
      </p>
    )
  }

  return <div className="text-xs text-slate-300 leading-relaxed">{blocks}</div>
}

export const CoachPanel: React.FC<Props> = ({
  comparison,
  debrief,
  loadingDebrief,
  geminiConfigured,
  canEdit,
  onRefreshDebrief,
  onCollapse,
  fullWidth = false,
}) => {
  const { isDe, tr } = useI18n()
  const quickQuestions = isDe ? QUICK_QUESTIONS_DE : QUICK_QUESTIONS_EN
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [input, setInput] = useState('')
  const [asking, setAsking] = useState(false)
  const [synthAudio, setSynthAudio] = useState(false)
  const audioRef = useRef<HTMLAudioElement>(null)

  const handlePlayPitRadio = async () => {
    setSynthAudio(true)
    try {
      await onRefreshDebrief({ generateAudio: true })
      setTimeout(() => {
        if (audioRef.current) {
          audioRef.current.load()
          audioRef.current.play().catch(() => {})
        }
      }, 150)
    } finally {
      setSynthAudio(false)
    }
  }

  const sendQuestion = async (q: string) => {
    const trimmed = q.trim()
    if (!trimmed || asking) return
    const nextHistory: ChatMsg[] = [...messages, { role: 'user', content: trimmed }]
    setMessages(nextHistory)
    setInput('')
    setAsking(true)
    try {
      const res = await api.chatWithCoach(
        comparison.lap.id,
        trimmed,
        messages,
        comparison.reference_lap.id
      )
      setMessages([...nextHistory, { role: 'assistant', content: res.answer }])
    } catch (err) {
      setMessages([
        ...nextHistory,
        {
          role: 'assistant',
          content: `${tr('Fehler', 'Error')}: ${err instanceof Error ? err.message : String(err)}`,
        },
      ])
    } finally {
      setAsking(false)
    }
  }

  return (
    <section
      className={`${
        fullWidth ? 'w-full' : 'w-96 shrink-0 border-l border-carbon-700'
      } bg-carbon-900 flex flex-col h-full overflow-hidden`}
    >
      {/* Header */}
      <div className="p-3 border-b border-carbon-700 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-md bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
            <Bot className="w-4 h-4 text-cyan-300" />
          </div>
          <div>
            <h2 className="text-xs font-bold text-slate-100">{tr('KI-Renningenieur', 'AI Race Engineer')}</h2>
            <p className="text-[10px] text-slate-400">
              {debrief?.model_used === 'deterministic-fallback'
                ? tr('Lokale Telemetrie-Analyse (Gemini Key optional)', 'Local telemetry analysis (Gemini key optional)')
                : debrief?.model_used || (geminiConfigured ? tr('Gemini Cloud aktiv', 'Gemini Cloud active') : tr('Bereit', 'Ready'))}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {canEdit && (
            <button
              onClick={() => onRefreshDebrief({ forceRefresh: true })}
              disabled={loadingDebrief}
              className="p-1.5 rounded bg-carbon-800 border border-carbon-700 text-slate-300 hover:text-cyan-300 disabled:opacity-50 transition"
              title={tr('Runden-Debriefing neu generieren', 'Regenerate lap debrief')}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingDebrief ? 'animate-spin' : ''}`} />
            </button>
          )}
          {onCollapse && (
            <button
              onClick={onCollapse}
              title={tr('KI-Coach-Spalte schließen', 'Collapse AI Coach panel')}
              className="p-1.5 rounded hover:bg-carbon-800 text-slate-400 hover:text-slate-100 transition"
            >
              <PanelRightClose className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Debrief Content */}
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {/* Post-Lap Pit Radio Preview Box (Display Well + Clear Secondary Action Button) */}
        <div className="rounded-lg border border-carbon-800 bg-carbon-950 p-3">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <Radio className="w-3.5 h-3.5 text-cyan-400" />
              {tr('Boxenfunk nach Zieldurchfahrt', 'Post-Lap Pit Radio')}
            </span>
            {canEdit && (
              <button
                onClick={handlePlayPitRadio}
                disabled={synthAudio || !geminiConfigured}
                title={
                  geminiConfigured
                    ? tr('Boxenfunk über Gemini Cloud-TTS anhören', 'Listen via Cloud TTS pit radio')
                    : tr('API-Key in den Einstellungen eintragen für Sprachausgabe', 'Configure API key in Settings for voice radio')
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-carbon-800 text-slate-100 border border-carbon-600 hover:border-cyan-400/70 disabled:opacity-40 transition"
              >
                <Volume2 className="w-3 h-3 text-cyan-400" />
                {synthAudio ? tr('Lädt...', 'Loading...') : tr('Anhören', 'Listen')}
              </button>
            )}
          </div>
          <p className="text-xs text-slate-200 italic leading-relaxed">
            {isDe
              ? `„${debrief?.radio_script || 'Lade Auswertung...'}“`
              : `"${debrief?.radio_script || 'Loading debrief...'}"`}
          </p>
          {debrief?.audio_url && (
            <AuthAudio
              ref={audioRef}
              controls
              src={debrief.audio_url}
              className="w-full h-7 mt-2 opacity-90"
            />
          )}
        </div>

        {/* Detailed Debrief */}
        <div className="rounded-lg border border-carbon-800 bg-carbon-950 p-3">
          <div className="flex items-center gap-1.5 mb-2">
            <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
            <span className="text-xs font-semibold text-slate-100">
              {debrief?.headline || tr('Auswertung wird erstellt...', 'Generating analysis...')}
            </span>
          </div>
          <div className="space-y-1">
            {loadingDebrief ? (
              <p className="text-xs text-slate-400 animate-pulse">
                {tr('Analysiere Kurven-Deltas und Bremspunkte...', 'Analyzing corner deltas and braking points...')}
              </p>
            ) : (
              <MarkdownContent text={debrief?.detailed_markdown || ''} />
            )}
          </div>
        </div>

        {/* Tyre Status Card */}
        <div className="rounded-lg border border-carbon-800 bg-carbon-950 p-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
            {tr('Reifentemperaturen (Ø Runde)', 'Tyre Temperatures (Lap Avg)')}
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs font-mono tabular-nums">
            {[
              ['FL', comparison.tyre_summary.fl_avg_c],
              ['FR', comparison.tyre_summary.fr_avg_c],
              ['RL', comparison.tyre_summary.rl_avg_c],
              ['RR', comparison.tyre_summary.rr_avg_c],
            ].map(([pos, temp]) => {
              const t = Number(temp)
              const color =
                t > 96 ? 'text-rose-400 border-rose-500/40' : t > 88 ? 'text-amber-300 border-amber-500/30' : 'text-emerald-400 border-emerald-500/30'
              return (
                <div
                  key={String(pos)}
                  className={`px-2.5 py-1.5 rounded bg-carbon-900 border ${color} flex items-center justify-between`}
                >
                  <span className="text-slate-400">{pos}</span>
                  <span className="font-semibold">{t > 0 ? `${t.toFixed(1)}°C` : '—'}</span>
                </div>
              )
            })}
          </div>
          <p className="text-[11px] text-slate-400 mt-2">{comparison.tyre_summary.trend_note}</p>
        </div>

        {/* Interactive Coach Q&A */}
        <div className="pt-2 border-t border-carbon-700">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
            {tr('Rückfragen zur Runde', 'Ask About This Lap')}
          </div>
          {messages.length === 0 && (
            <div className="flex flex-wrap gap-1.5 mb-2">
              {quickQuestions.map((q) => (
                <button
                  key={q}
                  onClick={() => sendQuestion(q)}
                  className="text-left text-[11px] px-2 py-1 rounded bg-carbon-800 border border-carbon-700 text-slate-300 hover:border-cyan-500/50 hover:text-cyan-200 transition"
                >
                  {q}
                </button>
              ))}
            </div>
          )}
          <div className="space-y-2">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`p-2.5 rounded-lg text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-cyan-500/15 border border-cyan-500/30 text-cyan-100 ml-6 whitespace-pre-wrap'
                    : 'bg-carbon-800 border border-carbon-700 text-slate-200 mr-4'
                }`}
              >
                {m.role === 'assistant' ? <MarkdownContent text={m.content} /> : m.content}
              </div>
            ))}
            {asking && (
              <div className="text-xs text-slate-400 animate-pulse">
                {tr('Renningenieur analysiert...', 'Race engineer analyzing...')}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Chat Input (Driver/Admin only) */}
      {canEdit ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            sendQuestion(input)
          }}
          className="p-2.5 border-t border-carbon-700 bg-carbon-950 flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={tr('Frage zu einer Kurve oder Fahrtechnik...', 'Ask about a corner or driving technique...')}
            className="flex-1 bg-carbon-800 border border-carbon-700 rounded px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
          />
          <button
            type="submit"
            disabled={asking || !input.trim()}
            className="px-2.5 py-1.5 rounded bg-cyan-500 text-carbon-950 font-semibold hover:bg-cyan-400 disabled:opacity-40 transition"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
      ) : (
        <div className="p-2.5 border-t border-carbon-700 bg-carbon-950 text-[11px] text-slate-500 text-center">
          {tr('Beobachter-Modus (Nur Lesen) — zum Chatten oben anmelden.', 'Spectator mode (read-only) — sign in to chat.')}
        </div>
      )}
    </section>
  )
}
