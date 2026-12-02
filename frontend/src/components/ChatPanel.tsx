import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, MessageCircle, ScanSearch, Send } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api } from '@/api'
import { mockChatQuestion } from '@/api/mocks'
import { ChatText } from '@/components/ChatText'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { chatKey, emptyConversation, sendSiteMessage } from '@/lib/siteChat'
import type { EstadoSede } from '@/types/api'

const desktopQuery = '(min-width: 64rem)'
const isDemo = import.meta.env.VITE_USE_MOCK === 'true'
const suggestions = [
  '¿En qué se va mi gasto de electricidad?',
  '¿Por qué me cobran multas en el recibo?',
  '¿Qué está fallando y qué me conviene hacer primero?',
]

function subscribeToDesktop(callback: () => void) {
  const media = window.matchMedia(desktopQuery)
  media.addEventListener('change', callback)
  return () => media.removeEventListener('change', callback)
}

type ChatPanelProps = { siteId: number; siteName?: string; state?: EstadoSede; unavailable: boolean }

export function ChatPanel({ siteId, siteName, state, unavailable }: ChatPanelProps) {
  const desktop = useSyncExternalStore(subscribeToDesktop, () => window.matchMedia(desktopQuery).matches, () => true)
  const client = useQueryClient()
  const { data: conversation } = useQuery({
    queryKey: chatKey(siteId),
    queryFn: () => emptyConversation,
    initialData: emptyConversation,
    enabled: false,
    gcTime: Infinity,
  })
  const [draft, setDraft] = useState('')
  const viewport = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const attachViewport = useCallback((element: HTMLDivElement | null) => {
    viewport.current = element
    if (element) element.scrollTop = element.scrollHeight
  }, [])
  const { messages, pending, failed } = conversation
  const ready = state === 'lista' && !unavailable
  const blocked = unavailable || state === 'error' ? 'El chat no está disponible porque no pudimos cargar el análisis de la sede.' :
    state === 'procesando' ? 'Podrás conversar cuando termine la investigación de esta sede.' : 'Estamos cargando la sede.'
  const demoQuestion = mockChatQuestion(siteId)
  const questions = isDemo ? (demoQuestion ? [demoQuestion] : []) : suggestions

  useEffect(() => {
    if (viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight
  }, [messages, pending, failed])

  function send(text: string, clearDraft = false) {
    if (!ready || !text.trim() || client.getQueryData<typeof conversation>(chatKey(siteId))?.pending) return
    if (clearDraft) setDraft('')
    input.current?.focus({ preventScroll: true })
    void sendSiteMessage(client, api.enviarChat, siteId, text)
  }

  const body = (
    <>
      {isDemo && <p className="shrink-0 border-b border-border px-4 py-2 text-sm text-muted-foreground">Modo demostración · Respuestas de ejemplo</p>}
      <div
        ref={attachViewport}
        tabIndex={0}
        role="log"
        aria-label="Conversación con Sherwatt"
        className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain scroll-py-4 p-4 text-sm leading-relaxed focus-visible:outline-offset-[-2px]"
      >
        <p className="rounded-panel rounded-tl-sm border border-border bg-background p-3">Hola, soy Sherwatt. Puedo ayudarte a entender el gasto eléctrico de tu sede y qué hacer al respecto.</p>
        {!ready && <p role="status" className="text-muted-foreground">{blocked}</p>}
        {ready && isDemo && !demoQuestion && <p className="text-muted-foreground">Esta sede de demostración no tiene respuestas preparadas.</p>}
        {ready && messages.length === 0 && questions.length > 0 && (
          <ul aria-label="Preguntas sugeridas" className="space-y-2">
            {questions.map((question) => (
              <li key={question}>
                <button type="button" disabled={Boolean(pending)} onClick={() => send(question)} className="w-full rounded-control border border-input px-3 py-2 text-left font-medium text-primary hover:bg-background disabled:cursor-wait">
                  {question}
                </button>
              </li>
            ))}
          </ul>
        )}
        <ol aria-label="Mensajes" className="space-y-3">
          {[...messages, ...(pending || failed ? [{ rol: 'usuario' as const, texto: pending ?? failed?.message ?? '', sources: undefined }] : [])].map(({ rol, texto, sources }, index) => (
            <li key={index} className={`max-w-[95%] rounded-panel p-3 [overflow-wrap:anywhere] ${rol === 'usuario' ? 'ml-auto rounded-tr-sm bg-primary text-primary-foreground' : 'rounded-tl-sm border border-border bg-background'}`}>
              <p className="mb-1 font-semibold">{rol === 'usuario' ? 'Tú' : 'Sherwatt'}</p>
              {rol === 'usuario' ? <p className="whitespace-pre-wrap">{texto}</p> : <ChatText text={texto} />}
              {Boolean(sources?.length) && (
                <details className="mt-2 border-t border-border pt-2 text-muted-foreground">
                  <summary className="cursor-pointer font-medium"><BookOpen aria-hidden="true" className="mr-1 inline size-4 align-text-bottom" /> Fuentes</summary>
                  <ul className="mt-1 list-disc space-y-1 pl-4">{sources?.map((source, i) => <li key={i}>{source}</li>)}</ul>
                </details>
              )}
            </li>
          ))}
        </ol>
        {pending && <p role="status" className="text-muted-foreground">Sherwatt está revisando tus datos…</p>}
        {failed && (
          <div className="space-y-2">
            <p role="alert" className="text-critical-text [overflow-wrap:anywhere]">{failed.error}</p>
            <button type="button" disabled={!ready} onClick={() => send(failed.message)} className="rounded-control border border-input px-3 py-2 font-semibold text-primary hover:bg-background disabled:cursor-not-allowed">Reintentar pregunta</button>
          </div>
        )}
      </div>
      <form className="shrink-0 space-y-2 border-t border-border bg-background p-4" onSubmit={(event) => { event.preventDefault(); send(draft, true) }}>
        <label htmlFor="chat-message" className="block text-sm font-semibold">Tu pregunta</label>
        <div className="flex items-end gap-2">
          <textarea
            id="chat-message"
            ref={input}
            rows={2}
            disabled={!ready}
            value={draft}
            onChange={(event) => setDraft(event.currentTarget.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
              event.preventDefault()
              send(draft, true)
            }}
            className="min-w-0 flex-1 resize-none rounded-control border border-border bg-card px-3 py-2 text-base"
          />
          <button type="submit" aria-label="Enviar pregunta" disabled={!ready || Boolean(pending) || !draft.trim()} className="grid size-11 shrink-0 place-items-center rounded-control bg-primary text-primary-foreground disabled:cursor-not-allowed">
            <Send aria-hidden="true" className="size-5" />
          </button>
        </div>
      </form>
    </>
  )

  const context = siteName ? `Sede: ${siteName}` : 'Chat de la sede'

  if (desktop) return (
    <aside aria-label="Chat de la sede" className="sticky top-4 col-start-2 row-start-1 flex h-[min(42rem,calc(100dvh-2rem))] min-h-0 min-w-0 flex-col self-start overflow-hidden rounded-panel border border-border bg-card shadow-surface">
      <header className="shrink-0 space-y-1 rounded-t-panel border-b border-border bg-foreground p-4 text-card">
        <h2 className="flex items-center gap-2 font-bold"><ScanSearch aria-hidden="true" className="size-5 text-[var(--smart-mint)]" /> Sherwatt</h2>
        <p className="text-sm text-[var(--smart-mint)]">Tu detective energético</p>
        <p className="text-sm font-medium [overflow-wrap:anywhere]">{context}</p>
      </header>
      {body}
    </aside>
  )

  return (
    <Dialog>
      <DialogTrigger className="inline-flex items-center gap-2 justify-self-start rounded-control bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground">
        <MessageCircle aria-hidden="true" className="size-5" /> Abrir chat con Sherwatt
      </DialogTrigger>
      <DialogContent closeLabel="Cerrar chat" className="[&>button]:bg-card flex h-[min(42rem,calc(100dvh-1rem))] min-h-0 max-w-lg flex-col overflow-hidden p-0 sm:p-0">
        <header className="shrink-0 space-y-1 rounded-t-panel border-b border-border bg-foreground p-4 pr-14 text-card">
          <DialogTitle className="flex items-center gap-2 font-heading text-section-title font-bold"><ScanSearch aria-hidden="true" className="size-5 text-[var(--smart-mint)]" /> Sherwatt</DialogTitle>
          <DialogDescription className="text-sm text-[var(--smart-mint)]">Tu detective energético</DialogDescription>
          <p className="text-sm font-medium [overflow-wrap:anywhere]">{context}</p>
        </header>
        {body}
      </DialogContent>
    </Dialog>
  )
}
