import client from './client'

export interface ConversationItem {
  id: number
  user_id: number
  title: string
  message_count: number
  last_message_preview: string | null
  created_at: string
  updated_at: string
}

export interface MessageItem {
  id: number
  conversation_id: number
  role: string
  content: string
  citations: Citation[] | null
  is_rejected?: boolean
  blocked?: boolean
  unsafe?: boolean
  latency_ms?: number | null
  token_usage?: Record<string, number | null> | null
  created_at: string
}

export interface Citation {
  chunk_id: string
  document_id?: number | null
  chunk_index?: number | null
  document_name: string
  version?: string | null
  parent_chunk_id?: string | null
  content_preview: string
  score: number
}

export async function getConversations(): Promise<ConversationItem[]> {
  const { data } = await client.get('/conversations')
  return data
}

export async function createConversation(title?: string): Promise<ConversationItem> {
  const { data } = await client.post('/conversations', { title: title || '新对话' })
  return data
}

export async function updateConversation(id: number, title: string): Promise<void> {
  await client.put(`/conversations/${id}`, { title })
}

export async function deleteConversation(id: number): Promise<void> {
  await client.delete(`/conversations/${id}`)
}

export async function getMessages(conversationId: number): Promise<MessageItem[]> {
  const { data } = await client.get(`/conversations/${conversationId}/messages`)
  return data
}
