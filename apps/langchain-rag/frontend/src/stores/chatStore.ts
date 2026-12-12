import { create } from 'zustand'
import type { ConversationItem, MessageItem } from '../api/conversations'

interface ChatState {
  conversations: ConversationItem[]
  currentConversationId: number | null
  messages: MessageItem[]
  streamingContent: string
  isStreaming: boolean
  setConversations: (convos: ConversationItem[]) => void
  addConversation: (convo: ConversationItem) => void
  removeConversation: (id: number) => void
  setCurrentConversation: (id: number | null) => void
  setMessages: (msgs: MessageItem[]) => void
  addMessage: (msg: MessageItem) => void
  setStreaming: (val: boolean) => void
  appendStreamContent: (text: string) => void
  clearStreamContent: () => void
  reset: () => void
}

export const useChatStore = create<ChatState>((set) => ({
  conversations: [],
  currentConversationId: null,
  messages: [],
  streamingContent: '',
  isStreaming: false,
  setConversations: (convos) => set({ conversations: convos }),
  addConversation: (convo) =>
    set((s) => ({ conversations: [convo, ...s.conversations] })),
  removeConversation: (id) =>
    set((s) => ({
      conversations: s.conversations.filter((c) => c.id !== id),
      currentConversationId:
        s.currentConversationId === id ? null : s.currentConversationId,
    })),
  setCurrentConversation: (id) => set({ currentConversationId: id, messages: [] }),
  setMessages: (msgs) => set({ messages: msgs }),
  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  setStreaming: (val) => set({ isStreaming: val }),
  appendStreamContent: (text) =>
    set((s) => ({ streamingContent: s.streamingContent + text })),
  clearStreamContent: () => set({ streamingContent: '' }),
  reset: () => set({
    conversations: [],
    currentConversationId: null,
    messages: [],
    streamingContent: '',
    isStreaming: false,
  }),
}))
