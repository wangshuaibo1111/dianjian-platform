import type { Citation } from './conversations'
import { getAccessToken } from '../utils/tokenStorage'

export interface ChatMeta {
  rejected: boolean
  blocked: boolean
  unsafe: boolean
  reason: string
  latency_ms?: number | null
  token_usage?: Record<string, number | null> | null
}

export async function sendMessage(
  conversationId: number,
  message: string,
  images: string[] = [],
  onChunk: (text: string) => void,
  onDone: (fullContent: string, citations: Citation[], meta: ChatMeta) => void,
  onError: (err: Error) => void
): Promise<void> {
  const token = getAccessToken()
  const response = await fetch(`/api/chat/${conversationId}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message, images }),
  })

  if (!response.ok) {
    const text = await response.text()
    onError(new Error(text || 'Request failed'))
    return
  }

  const reader = response.body?.getReader()
  if (!reader) {
    onError(new Error('No response body'))
    return
  }

  const decoder = new TextDecoder()
  let fullContent = ''
  let citations: Citation[] = []
  let meta: ChatMeta = { rejected: false, blocked: false, unsafe: false, reason: 'ok', latency_ms: null, token_usage: null }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      const chunk = decoder.decode(value, { stream: true })
      const lines = chunk.split('\n')

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const data = line.slice(6).trim()
          if (data === '[DONE]') continue
          try {
            const parsed = JSON.parse(data)
            if (parsed.type === 'token') {
              fullContent += parsed.content
              onChunk(parsed.content)
            } else if (parsed.type === 'citations') {
              citations = parsed.citations
            } else if (parsed.type === 'meta') {
              meta = {
                rejected: Boolean(parsed.rejected),
                blocked: Boolean(parsed.blocked),
                unsafe: Boolean(parsed.unsafe),
                reason: parsed.reason || 'ok',
                latency_ms: parsed.latency_ms ?? null,
                token_usage: parsed.token_usage ?? null,
              }
            }
          } catch {
            fullContent += data
            onChunk(data)
          }
        }
      }
    }
  } catch (err) {
    onError(err instanceof Error ? err : new Error('Stream error'))
    return
  }

  onDone(fullContent, citations, meta)
}
