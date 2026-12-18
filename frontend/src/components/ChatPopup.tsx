import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react'
import {
  Bot,
  KeyRound,
  Plus,
  Send,
  X,
} from 'lucide-react'
import {
  fetchChatStatus,
  resolveApiUrl,
  sendChatMessage,
} from '../lib/api'
import { HAZARD_META } from '../lib/constants'
import type {
  BuildingProperties,
  ChatHistoryItem,
  ChatStatusResponse,
  ClusterSummary,
} from '../types/geosentry'

export interface ExternalChatTrigger {
  prompt: string
  buildingId: string | null
  clusterId: string | null
  seq: number
}

interface ChatPopupProps {
  open: boolean
  onClose: () => void
  selectedBuilding: BuildingProperties | null
  selectedCluster: ClusterSummary | null
  onSelectBuildingById: (buildingId: string) => void
  externalTrigger: ExternalChatTrigger | null
}

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: string[]
  images?: string[]
  mode?: 'rag' | 'offline_report' | 'placeholder'
  modelUsed?: string | null
}

const LOCAL_KEY_STORAGE = 'geosentry_gemini_api_key'
const ARABIC_CHAR_RE = /[\u0600-\u06FF]/
const BUILDING_TOKEN_RE = /\b(KJ\d{2}_\d{5})\b/g

function renderInlineFormatting(
  text: string,
  onClickBuilding: (buildingId: string) => void,
): ReactNode[] {
  // Split by bold (**...**), inline code (`...`), or bare building IDs (KJ14_00086)
  const tokenRe = /(\*\*[^*]+\*\*|`[^`]+`|\bKJ\d{2}_\d{5}\b)/g
  const parts = text.split(tokenRe)

  return parts.map((part, idx) => {
    if (!part) return null

    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      const inner = part.slice(2, -2)
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {renderInlineFormatting(inner, onClickBuilding)}
        </strong>
      )
    }

    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      const inner = part.slice(1, -1)
      if (/^KJ\d{2}_\d{5}$/.test(inner)) {
        return (
          <button
            key={idx}
            type="button"
            onClick={() => onClickBuilding(inner)}
            className="inline-flex items-center rounded bg-slate-100 hover:bg-slate-200 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-slate-900 transition-colors cursor-pointer"
            title={`Locate ${inner} on map`}
          >
            {inner}
          </button>
        )
      }
      return (
        <span
          key={idx}
          className="rounded bg-slate-100 px-1 py-0.5 text-[11px] font-medium tabular-nums text-slate-800"
        >
          {inner}
        </span>
      )
    }

    if (BUILDING_TOKEN_RE.test(part)) {
      BUILDING_TOKEN_RE.lastIndex = 0
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onClickBuilding(part)}
          className="inline-flex items-center rounded bg-slate-100 hover:bg-slate-200 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-slate-900 transition-colors cursor-pointer"
          title={`Locate ${part} on map`}
        >
          {part}
        </button>
      )
    }

    return <span key={idx}>{part}</span>
  })
}

function MarkdownContent({
  content,
  onClickBuilding,
}: {
  content: string
  onClickBuilding: (buildingId: string) => void
}) {
  const isRtl = ARABIC_CHAR_RE.test(content)
  const lines = content.split(/\r?\n/)
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const raw = lines[i]
    const trimmed = raw.trim()

    if (!trimmed) {
      i += 1
      continue
    }

    // Markdown table block
    if (
      trimmed.startsWith('|') &&
      i + 1 < lines.length &&
      /^\s*\|[\s\-:|]+\|\s*$/.test(lines[i + 1])
    ) {
      const parseCells = (rowStr: string) =>
        rowStr
          .trim()
          .replace(/^\|/, '')
          .replace(/\|$/, '')
          .split('|')
          .map((c) => c.trim())

      const headers = parseCells(trimmed)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        rows.push(parseCells(lines[i]))
        i += 1
      }

      blocks.push(
        <div
          key={`tbl-${i}`}
          className="my-2 overflow-x-auto rounded border border-slate-200 bg-white"
        >
          <table className="w-full border-collapse text-[11px] tabular-nums">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200">
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    className="px-2 py-1.5 text-start font-semibold text-slate-700"
                  >
                    {renderInlineFormatting(h, onClickBuilding)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, rIdx) => (
                <tr
                  key={rIdx}
                  className="border-b last:border-b-0 border-slate-100"
                >
                  {r.map((cell, cIdx) => (
                    <td key={cIdx} className="px-2 py-1.5 text-slate-800">
                      {renderInlineFormatting(cell, onClickBuilding)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
      continue
    }

    // Headings
    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)$/)
    if (headingMatch) {
      blocks.push(
        <div
          key={`h-${i}`}
          className="pt-1 text-xs font-semibold text-slate-900"
        >
          {renderInlineFormatting(headingMatch[2], onClickBuilding)}
        </div>,
      )
      i += 1
      continue
    }

    // Blockquote / notice
    if (trimmed.startsWith('>')) {
      const quoteText = trimmed.replace(/^>\s*/, '')
      blocks.push(
        <div
          key={`q-${i}`}
          className="rounded bg-slate-100 px-2.5 py-1.5 text-[11px] text-slate-700"
        >
          {renderInlineFormatting(quoteText, onClickBuilding)}
        </div>,
      )
      i += 1
      continue
    }

    // Bullet list
    if (/^[-*]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ''))
        i += 1
      }
      blocks.push(
        <ul key={`ul-${i}`} className="space-y-1 ps-4 list-disc">
          {items.map((item, idx) => (
            <li key={idx} className="text-xs leading-relaxed text-slate-800">
              {renderInlineFormatting(item, onClickBuilding)}
            </li>
          ))}
        </ul>,
      )
      continue
    }

    // Numbered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''))
        i += 1
      }
      blocks.push(
        <ol key={`ol-${i}`} className="space-y-1 ps-4 list-decimal">
          {items.map((item, idx) => (
            <li key={idx} className="text-xs leading-relaxed text-slate-800">
              {renderInlineFormatting(item, onClickBuilding)}
            </li>
          ))}
        </ol>,
      )
      continue
    }

    // Standard paragraph
    blocks.push(
      <p key={`p-${i}`} className="text-xs leading-relaxed text-slate-800">
        {renderInlineFormatting(trimmed, onClickBuilding)}
      </p>,
    )
    i += 1
  }

  return (
    <div dir={isRtl ? 'rtl' : 'ltr'} className="space-y-2">
      {blocks}
    </div>
  )
}

export function ChatPopup({
  open,
  onClose,
  selectedBuilding,
  selectedCluster,
  onSelectBuildingById,
  externalTrigger,
}: ChatPopupProps) {
  const [status, setStatus] = useState<ChatStatusResponse | null>(null)
  const [uiLang, setUiLang] = useState<'en' | 'ar'>('en')
  const [pinBuilding, setPinBuilding] = useState(true)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)

  const [showKeyDrawer, setShowKeyDrawer] = useState(false)
  const [customApiKey, setCustomApiKey] = useState<string>(() => {
    try {
      return localStorage.getItem(LOCAL_KEY_STORAGE) ?? ''
    } catch {
      return ''
    }
  })
  const [draftKey, setDraftKey] = useState(customApiKey)

  const scrollEndRef = useRef<HTMLDivElement | null>(null)
  const lastTriggerSeqRef = useRef<number>(0)

  // Re-pin context automatically whenever user clicks a new building on the map
  useEffect(() => {
    if (selectedBuilding) {
      setPinBuilding(true)
    }
  }, [selectedBuilding?.building_id])

  useEffect(() => {
    if (!open) return
    fetchChatStatus()
      .then(setStatus)
      .catch(() => {
        /* ignore offline status fetch errors */
      })
  }, [open])

  useEffect(() => {
    if (!open) return
    scrollEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending, open])

  const hasLiveGeminiKey = Boolean(
    status?.has_server_api_key || customApiKey.trim(),
  )

  const dispatchMessage = useCallback(
    async (
      rawText: string,
      overrideBuildingId?: string | null,
      overrideClusterId?: string | null,
    ) => {
      const trimmed = rawText.trim()
      if (!trimmed || sending) return

      const historySnapshot: ChatHistoryItem[] = messages.map((m) => ({
        role: m.role,
        content: m.content,
      }))

      const userMsg: ChatMessage = {
        id: `u-${Date.now()}`,
        role: 'user',
        content: trimmed,
      }
      setMessages((prev) => [...prev, userMsg])
      setInput('')
      setSending(true)

      const resolvedLang: 'en' | 'ar' = ARABIC_CHAR_RE.test(trimmed)
        ? 'ar'
        : uiLang

      const targetBuildingId =
        overrideBuildingId !== undefined
          ? overrideBuildingId
          : pinBuilding && selectedBuilding
            ? selectedBuilding.building_id
            : null

      const targetClusterId =
        overrideClusterId !== undefined
          ? overrideClusterId
          : selectedBuilding && pinBuilding
            ? selectedBuilding.cluster_id
            : (selectedCluster?.cluster_id ?? null)

      try {
        const res = await sendChatMessage({
          message: trimmed,
          building_id: targetBuildingId,
          cluster_id: targetClusterId,
          history: historySnapshot,
          lang: resolvedLang,
          api_key: customApiKey.trim() || undefined,
        })

        const assistantMsg: ChatMessage = {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: res.answer,
          sources: res.sources,
          images: res.images,
          mode: res.mode,
          modelUsed: res.model_used,
        }
        setMessages((prev) => [...prev, assistantMsg])
      } catch (err) {
        const errMsg: ChatMessage = {
          id: `e-${Date.now()}`,
          role: 'assistant',
          content:
            err instanceof Error
              ? `Unable to reach Radar Sweep backend: ${err.message}`
              : 'Unable to reach Radar Sweep backend.',
          mode: 'offline_report',
        }
        setMessages((prev) => [...prev, errMsg])
      } finally {
        setSending(false)
      }
    },
    [
      customApiKey,
      messages,
      pinBuilding,
      selectedBuilding,
      selectedCluster,
      sending,
      uiLang,
    ],
  )

  // Handle "Explain this building with AI" button from the Right Building Inspector
  useEffect(() => {
    if (!externalTrigger) return
    if (externalTrigger.seq === lastTriggerSeqRef.current) return
    lastTriggerSeqRef.current = externalTrigger.seq
    setPinBuilding(true)
    void dispatchMessage(
      externalTrigger.prompt,
      externalTrigger.buildingId,
      externalTrigger.clusterId,
    )
  }, [externalTrigger, dispatchMessage])

  const suggestedPrompts = useMemo(() => {
    const bid =
      pinBuilding && selectedBuilding ? selectedBuilding.building_id : null
    const cid = selectedCluster?.cluster_id ?? 'cluster14'

    if (uiLang === 'ar') {
      return bid
        ? [
          `اشرحلي حالة المبنى ${bid} وليه واخد التصنيف ده؟`,
          `إيه التنبؤ المتوقع للمبنى ${bid} في 2021؟`,
          'قارن بين المناطق التلاتة من حيث سرعة الهبوط',
          'إيه أهم نقاط الضعف والاقتراحات لتحسين المشروع؟',
        ]
        : [
          `لخصلي وضع المباني في ${cid} وأخطر المباني فيها`,
          'قارن بين المناطق التلاتة من حيث سرعة الهبوط',
          'إزاي بيشتغل موديل التنبؤ والـ Anomaly Ranking؟',
          'إيه أهم فحوصات الجودة والاقتراحات لتحسين النتايج؟',
        ]
    }

    return bid
      ? [
        `Explain why ${bid} got its hazard status and priority tier`,
        `What is the 2021 forecast and selected model for ${bid}?`,
        'Compare all 3 Kujukuri clusters side by side',
        'Run quality checks and suggest improvements',
      ]
      : [
        `Summarize ${cid} and list its highest-risk buildings`,
        'Compare all 3 Kujukuri clusters side by side',
        'How do the anomaly ranking and 2021 forecast models work?',
        'Run quality checks and suggest next steps',
      ]
  }, [pinBuilding, selectedBuilding, selectedCluster, uiLang])

  const handleSaveKey = (e: FormEvent) => {
    e.preventDefault()
    const cleaned = draftKey.trim()
    setCustomApiKey(cleaned)
    try {
      if (cleaned) {
        localStorage.setItem(LOCAL_KEY_STORAGE, cleaned)
      } else {
        localStorage.removeItem(LOCAL_KEY_STORAGE)
      }
    } catch {
      /* ignore storage errors */
    }
    setShowKeyDrawer(false)
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    void dispatchMessage(input)
  }

  if (!open) return null

  const activeBuildingMeta =
    pinBuilding && selectedBuilding
      ? HAZARD_META[selectedBuilding.hazard_level]
      : null

  return (
    <section
      aria-label="Radar Sweep AI Assistant"
      className="absolute top-2.5 right-12 z-20 w-[392px] max-w-[calc(100%-56px)] h-[540px] max-h-[calc(100%-20px)] rounded-md border border-slate-200 bg-white shadow-lg flex flex-col overflow-hidden"
    >
      {/* Popup Header */}
      <div className="px-3.5 py-2.5 border-b border-slate-200 flex items-center justify-between gap-2 shrink-0 bg-white">
        <div className="flex items-center gap-2 min-w-0">
          <div className="h-6 w-6 rounded bg-slate-900 text-white flex items-center justify-center shrink-0">
            <Bot className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0">
            <div className="text-xs font-semibold text-slate-900 leading-tight truncate">
              Radar Sweep
            </div>
            <div className="flex items-center gap-1.5 text-[10px] text-slate-500">
              <span
                className="h-1.5 w-1.5 rounded-full shrink-0"
                style={{
                  backgroundColor: hasLiveGeminiKey ? '#16A34A' : '#D97706',
                }}
              />
              <span className="truncate">
                {hasLiveGeminiKey ? 'Gemini Agentic RAG' : 'Offline Report Mode'}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {/* Language Switcher (EN | عربي) */}
          <div
            role="group"
            aria-label="Response language"
            className="flex items-center rounded bg-slate-100 p-0.5 mr-0.5"
          >
            <button
              type="button"
              onClick={() => setUiLang('en')}
              className={`px-1.5 py-0.5 text-[10px] rounded transition-colors cursor-pointer ${uiLang === 'en'
                  ? 'bg-white text-slate-900 font-semibold shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setUiLang('ar')}
              className={`px-1.5 py-0.5 text-[10px] rounded transition-colors cursor-pointer ${uiLang === 'ar'
                  ? 'bg-white text-slate-900 font-semibold shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
                }`}
            >
              عربي
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              setDraftKey(customApiKey)
              setShowKeyDrawer((v) => !v)
            }}
            title="Configure Gemini API Key"
            aria-label="Configure Gemini API Key"
            className={`h-7 w-7 rounded flex items-center justify-center transition-colors cursor-pointer ${showKeyDrawer
                ? 'bg-slate-900 text-white'
                : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={() => setMessages([])}
            disabled={messages.length === 0 || sending}
            title="New chat"
            aria-label="New chat"
            className="h-7 w-7 rounded bg-slate-100 text-slate-700 hover:bg-slate-200 disabled:opacity-40 flex items-center justify-center transition-colors cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={onClose}
            title="Close AI chat"
            aria-label="Close AI chat"
            className="h-7 w-7 rounded bg-slate-100 text-slate-700 hover:bg-slate-200 flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Optional Gemini API Key Drawer */}
      {showKeyDrawer && (
        <form
          onSubmit={handleSaveKey}
          className="px-3.5 py-2.5 border-b border-slate-200 bg-slate-50 space-y-2 shrink-0"
        >
          <div className="flex items-center justify-between text-[11px]">
            <span className="font-semibold text-slate-900">
              Gemini API Key
            </span>
            <span className="text-slate-500">
              {status?.has_server_api_key
                ? 'Active in backend/.env'
                : 'Saved locally in browser'}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <input
              type="password"
              value={draftKey}
              onChange={(e) => setDraftKey(e.target.value)}
              placeholder={
                status?.has_server_api_key
                  ? 'Optional override key (AIza...)'
                  : 'Paste GEMINI_API_KEY (AIza...)'
              }
              className="h-7 flex-1 rounded border border-slate-300 bg-white px-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none"
            />
            <button
              type="submit"
              className="h-7 px-2.5 rounded bg-slate-900 text-white hover:bg-slate-800 text-[11px] font-medium cursor-pointer"
            >
              Save
            </button>
          </div>
        </form>
      )}

      {/* Active Map Context Strip */}
      <div className="px-3.5 py-1.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between gap-2 text-[11px] shrink-0">
        {selectedBuilding && pinBuilding ? (
          <>
            <div className="flex items-center gap-1.5 min-w-0">
              <span
                className="h-2 w-2 rounded-full shrink-0"
                style={{ backgroundColor: activeBuildingMeta?.color }}
              />
              <span className="text-slate-500">Context:</span>
              <span className="font-semibold tabular-nums text-slate-900 truncate">
                {selectedBuilding.building_id}
              </span>
              <span className="text-slate-400">·</span>
              <span className="text-slate-600 truncate">
                {selectedBuilding.cluster_id}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setPinBuilding(false)}
              className="px-1.5 py-0.5 rounded bg-slate-200/70 hover:bg-slate-200 text-[10px] font-medium text-slate-700 shrink-0 cursor-pointer"
            >
              All map
            </button>
          </>
        ) : (
          <>
            <div className="flex items-center gap-1.5 min-w-0 text-slate-600 truncate">
              <span className="text-slate-500">Scope:</span>
              <span className="font-medium text-slate-900 truncate">
                {selectedCluster ? selectedCluster.name : 'All Clusters (424)'}
              </span>
            </div>
            {selectedBuilding && !pinBuilding && (
              <button
                type="button"
                onClick={() => setPinBuilding(true)}
                className="px-1.5 py-0.5 rounded bg-slate-200/70 hover:bg-slate-200 text-[10px] font-medium text-slate-700 shrink-0 cursor-pointer tabular-nums"
              >
                Use {selectedBuilding.building_id}
              </button>
            )}
          </>
        )}
      </div>

      {/* Chat Conversation Body */}
      <div className="flex-1 overflow-y-auto p-3.5 space-y-3 bg-white">
        {messages.length === 0 ? (
          <div
            dir={uiLang === 'ar' ? 'rtl' : 'ltr'}
            className="space-y-3 pt-1"
          >
            <div className="rounded-md bg-slate-50 p-3 space-y-1">
              <div className="text-xs font-semibold text-slate-900">
                {uiLang === 'ar'
                  ? 'أهلاً! أنا Radar Sweep، مساعد GeoSentry الذكي'
                  : "Hi! I'm Radar Sweep, GeoSentry's InSAR AI Assistant"}
              </div>
              <p className="text-[11px] leading-relaxed text-slate-600">
                {uiLang === 'ar'
                  ? 'اسألني عن أي مبنى، أو قارن بين المناطق التلاتة، أو استفسر عن تنبؤات 2021 ومنهجية الرادار.'
                  : 'Ask about any building polygon, compare the 3 Kujukuri clusters, inspect 2021 forecasts, or audit data quality.'}
              </p>
              {!hasLiveGeminiKey && (
                <p className="pt-1 text-[10px] text-slate-500">
                  {uiLang === 'ar'
                    ? 'ملاحظة: شغال حالياً بالتقارير المحلية الفورية. اضغط على أيقونة المفتاح فوق لإضافة GEMINI_API_KEY وتفعيل المحادثة الكاملة.'
                    : 'Tip: Running instant local reports & BM25 search. Click the key icon above or set GEMINI_API_KEY in backend/.env for full Gemini reasoning.'}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {uiLang === 'ar' ? 'أسئلة مقترحة' : 'Suggested Questions'}
              </div>
              {suggestedPrompts.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => void dispatchMessage(prompt)}
                  className="w-full text-start rounded-md bg-slate-100 hover:bg-slate-200 px-3 py-2 text-xs text-slate-800 transition-colors cursor-pointer"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) =>
            msg.role === 'user' ? (
              <div key={msg.id} className="flex justify-end">
                <div
                  dir={ARABIC_CHAR_RE.test(msg.content) ? 'rtl' : 'ltr'}
                  className="max-w-[85%] rounded-md bg-slate-900 text-white px-3 py-2 text-xs leading-relaxed"
                >
                  {msg.content}
                </div>
              </div>
            ) : (
              <div key={msg.id} className="flex justify-start">
                <div className="w-full rounded-md bg-slate-50 p-3 space-y-2">
                  <MarkdownContent
                    content={msg.content}
                    onClickBuilding={onSelectBuildingById}
                  />

                  {msg.images && msg.images.length > 0 && (
                    <div className="space-y-2 pt-1">
                      {msg.images.map((imgUrl) => {
                        const fullUrl = resolveApiUrl(imgUrl)
                        return (
                          <a
                            key={imgUrl}
                            href={fullUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="block rounded border border-slate-200 bg-white overflow-hidden"
                            title="Open full-resolution plot"
                          >
                            <img
                              src={fullUrl}
                              alt="Radar Sweep plot"
                              className="w-full h-auto block"
                            />
                          </a>
                        )
                      })}
                    </div>
                  )}

                  {msg.sources && msg.sources.length > 0 && (
                    <div className="pt-1.5 border-t border-slate-200/80 flex flex-wrap items-center gap-1 text-[10px] text-slate-500">
                      <span className="font-medium text-slate-600">
                        Tools & Sources:
                      </span>
                      <span>{msg.sources.join(' · ')}</span>
                    </div>
                  )}
                </div>
              </div>
            ),
          )
        )}

        {sending && (
          <div className="flex justify-start">
            <div className="rounded-md bg-slate-50 px-3 py-2 flex items-center gap-2 text-xs text-slate-600">
              <div className="flex items-center gap-1 px-1">
                {[0, 1, 2].map((i) => (
                  <span
                    key={i}
                    className="w-1.5 h-1.5 rounded-full bg-slate-600 animate-bounce"
                    style={{ animationDelay: `${i * 150}ms` }}
                  />
                ))}
              </div>
              <span>
                {uiLang === 'ar'
                  ? 'Radar Sweep بيراجع أرقام الرادار...'
                  : 'Radar Sweep is querying InSAR data...'}
              </span>
            </div>
          </div>
        )}

        <div ref={scrollEndRef} />
      </div>

      {/* Input Footer */}
      <form
        onSubmit={handleSubmit}
        className="p-2.5 border-t border-slate-200 bg-white flex items-center gap-2 shrink-0"
      >
        <input
          type="text"
          dir={
            input
              ? ARABIC_CHAR_RE.test(input)
                ? 'rtl'
                : 'ltr'
              : uiLang === 'ar'
                ? 'rtl'
                : 'ltr'
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={sending}
          placeholder={
            uiLang === 'ar'
              ? 'اسأل عن مبنى، منطقة، أو تنبؤ 2021...'
              : 'Ask about a building, cluster, or 2021 forecast...'
          }
          className="h-8 flex-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none disabled:opacity-60"
        />
        <button
          type="submit"
          disabled={!input.trim() || sending}
          aria-label="Send message"
          className="h-8 w-8 shrink-0 rounded-md bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-40 flex items-center justify-center transition-colors cursor-pointer"
        >
          <Send className="h-3.5 w-3.5" />
        </button>
      </form>
    </section>
  )
}
