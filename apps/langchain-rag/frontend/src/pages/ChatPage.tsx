import { useEffect } from 'react'
import { useParams } from 'react-router-dom'
import { message } from 'antd'
import ChatWindow from '../components/Chat/ChatWindow'
import { useChatStore } from '../stores/chatStore'
import { getMessages, getConversations } from '../api/conversations'

export default function ChatPage() {
  const { id } = useParams<{ id: string }>()
  const { setCurrentConversation, setMessages, setConversations } = useChatStore()

  useEffect(() => {
    if (id) {
      setCurrentConversation(Number(id))
      loadMessages(Number(id))
    }
  }, [id])

  useEffect(() => {
    getConversations().then(setConversations).catch(() => {})
  }, [])

  const loadMessages = async (conversationId: number) => {
    try {
      const msgs = await getMessages(conversationId)
      setMessages(msgs)
    } catch {
      message.error('加载消息失败')
    }
  }

  return <ChatWindow />
}
