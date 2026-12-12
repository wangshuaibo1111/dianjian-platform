import { useState } from 'react'
import { Avatar, Typography, Button, Tag } from 'antd'
import { UserOutlined, RobotOutlined, FileSearchOutlined } from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import type { MessageItem } from '../../api/conversations'
import CitationCard from './CitationCard'

const { Text } = Typography

export default function MessageBubble({ message }: { message: MessageItem }) {
  const isUser = message.role === 'user'
  const [showCitations, setShowCitations] = useState(false)

  return (
    <div
      style={{
        display: 'flex',
        gap: 12,
        padding: '16px 20px',
        background: isUser ? '#fff' : '#f7f8fa',
        flexDirection: isUser ? 'row-reverse' : 'row',
      }}
    >
      <Avatar
        icon={isUser ? <UserOutlined /> : <RobotOutlined />}
        style={{
          background: isUser ? '#1677ff' : '#52c41a',
          flexShrink: 0,
        }}
      />
      <div style={{ maxWidth: '75%', minWidth: 0 }}>
        <div style={{ marginBottom: 4 }}>
          <Text strong style={{ fontSize: 13 }}>
            {isUser ? '我' : 'AI 助手'}
          </Text>
        </div>
        <div className="message-content" style={{ fontSize: 14, lineHeight: 1.7 }}>
          {isUser ? (
            <div style={{ whiteSpace: 'pre-wrap' }}>{message.content}</div>
          ) : (
            <ReactMarkdown>{message.content}</ReactMarkdown>
          )}
        </div>

        {/* Refusal / moderation badges */}
        {!isUser && message.is_rejected && !message.unsafe && (
          <Tag color="orange" style={{ marginTop: 8 }}>
            未在知识库中找到依据
          </Tag>
        )}
        {!isUser && message.unsafe && (
          <Tag color="red" style={{ marginTop: 8 }}>
            该请求无法执行
          </Tag>
        )}
        {!isUser && message.blocked && (
          <Tag color="red" style={{ marginTop: 8 }}>
            内容不合规
          </Tag>
        )}

        {/* Citations */}
        {!isUser && message.citations && message.citations.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <Button
              type="link"
              size="small"
              icon={<FileSearchOutlined />}
              onClick={() => setShowCitations(!showCitations)}
              style={{ padding: 0 }}
            >
              引用来源 ({message.citations.length}) {showCitations ? '收起' : '展开'}
            </Button>
            {showCitations && (
              <div style={{ marginTop: 8 }}>
                {message.citations.map((cite, idx) => (
                  <CitationCard key={cite.chunk_id || idx} citation={cite} />
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
