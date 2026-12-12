import { useEffect, useRef } from 'react'
import { Spin, Empty } from 'antd'
import type { MessageItem } from '../../api/conversations'
import MessageBubble from './MessageBubble'
import ChatInput from './ChatInput'
import { sendMessage } from '../../api/chat'
import { useChatStore } from '../../stores/chatStore'

export default function ChatWindow() {
  const {
    messages,
    addMessage,
    isStreaming,
    streamingContent,
    setStreaming,
    appendStreamContent,
    clearStreamContent,
    currentConversationId,
  } = useChatStore()
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingContent])

  const handleSend = async (text: string, images: string[]) => {
    if (!currentConversationId) return

    const displayText = text || '[image]'
    const userMsg: MessageItem = {
      id: Date.now(),
      conversation_id: currentConversationId,
      role: 'user',
      content: images.length > 0 ? `${displayText} ${'[image]'.repeat(images.length)}` : displayText,
      citations: null,
      created_at: new Date().toISOString(),
    }
    addMessage(userMsg)
    setStreaming(true)
    clearStreamContent()

    await sendMessage(
      currentConversationId,
      text,
      images,
      (chunk) => appendStreamContent(chunk),
      (fullContent, citations, meta) => {
        addMessage({
          id: Date.now() + 1,
          conversation_id: currentConversationId,
          role: 'assistant',
          content: fullContent,
          citations,
          is_rejected: meta.rejected,
          blocked: meta.blocked,
          unsafe: meta.unsafe,
          latency_ms: meta.latency_ms ?? null,
          token_usage: meta.token_usage ?? null,
          created_at: new Date().toISOString(),
        })
        clearStreamContent()
        setStreaming(false)
      },
      (err) => {
        addMessage({
          id: Date.now() + 1,
          conversation_id: currentConversationId,
          role: 'assistant',
          content: `❌ 抱歉，回答生成失败：${err.message}`,
          citations: null,
          created_at: new Date().toISOString(),
        })
        clearStreamContent()
        setStreaming(false)
      }
    )
  }

  if (!currentConversationId) {
    return (
      <div style={{
        position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
        display: 'flex', justifyContent: 'center', alignItems: 'center',
      }}>
        <Empty description="选择或创建一个会话开始问答" />
      </div>
    )
  }

  return (
    <div style={{
      position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
      display: 'flex', flexDirection: 'column',
    }}>
      <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}
        {isStreaming && streamingContent && (
          <MessageBubble
            message={{
              id: 0,
              conversation_id: currentConversationId,
              role: 'assistant',
              content: streamingContent,
              citations: null,
              created_at: new Date().toISOString(),
            }}
          />
        )}
        {isStreaming && !streamingContent && (
          <div style={{ textAlign: 'center', padding: 20 }}>
            <Spin tip="思考中..." />
          </div>
        )}
        <div ref={bottomRef} />
      </div>
      <ChatInput onSend={handleSend} disabled={isStreaming} />
    </div>
  )
}
