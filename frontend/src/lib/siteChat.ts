import type { QueryClient } from '@tanstack/react-query'
import type { ApiClient } from '@/api/client'
import type { MensajeChat } from '@/types/api'

type ChatMessage = MensajeChat & { sources?: string[] }
type Conversation = {
  messages: ChatMessage[]
  pending?: string
  failed?: { message: string; error: string }
}

export const emptyConversation: Conversation = { messages: [] }
export const chatKey = (siteId: number) => ['sede', siteId, 'chat'] as const

export async function sendSiteMessage(
  client: QueryClient, send: ApiClient['enviarChat'], siteId: number, text: string,
) {
  const key = chatKey(siteId)
  const conversation = client.getQueryData<Conversation>(key) ?? emptyConversation
  const mensaje = text.trim()
  if (!mensaje || conversation.pending) return

  const historial = conversation.messages.map(({ rol, texto }) => ({ rol, texto }))
  client.setQueryData<Conversation>(key, { messages: conversation.messages, pending: mensaje })
  try {
    const { respuesta, fuentes } = await send(siteId, { mensaje, historial })
    client.setQueryData<Conversation>(key, {
      messages: [
        ...conversation.messages,
        { rol: 'usuario', texto: mensaje },
        { rol: 'asistente', texto: respuesta, sources: fuentes },
      ],
    })
  } catch (error) {
    client.setQueryData<Conversation>(key, {
      messages: conversation.messages,
      failed: {
        message: mensaje,
        error: error instanceof Error ? error.message : 'No pudimos enviar tu pregunta.',
      },
    })
  }
}
