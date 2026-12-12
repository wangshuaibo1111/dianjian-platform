import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { List, Button, Typography, Popconfirm, message, Spin } from 'antd'
import { PlusOutlined, DeleteOutlined, MessageOutlined } from '@ant-design/icons'
import {
  getConversations,
  createConversation,
  deleteConversation,
  type ConversationItem,
} from '../../api/conversations'
import { useChatStore } from '../../stores/chatStore'

const { Text } = Typography

export default function Sidebar() {
  const navigate = useNavigate()
  const { id } = useParams()
  const [loading, setLoading] = useState(false)
  const [creating, setCreating] = useState(false)
  const {
    conversations,
    setConversations,
    addConversation,
    removeConversation,
    setCurrentConversation,
  } = useChatStore()

  // Load conversations
  const loadConversations = async () => {
    setLoading(true)
    try {
      const data = await getConversations()
      setConversations(data)
    } catch {
      message.error('加载会话列表失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadConversations()
  }, [])

  // Create new conversation
  const handleCreate = async () => {
    setCreating(true)
    try {
      const convo = await createConversation()
      addConversation(convo)
      navigate(`/chat/${convo.id}`)
    } catch {
      message.error('创建会话失败')
    } finally {
      setCreating(false)
    }
  }

  // Delete conversation
  const handleDelete = async (conversationId: number) => {
    try {
      await deleteConversation(conversationId)
      removeConversation(conversationId)
      if (String(conversationId) === id) {
        navigate('/chat')
      }
      message.success('会话已删除')
    } catch {
      message.error('删除会话失败')
    }
  }

  return (
    <div style={{ padding: 12, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Button
        type="primary"
        icon={<PlusOutlined />}
        onClick={handleCreate}
        loading={creating}
        block
        style={{ marginBottom: 12 }}
      >
        新建会话
      </Button>

      {loading ? (
        <div style={{ textAlign: 'center', padding: 20 }}>
          <Spin />
        </div>
      ) : (
        <List
          dataSource={conversations}
          renderItem={(item: ConversationItem) => (
            <List.Item
              onClick={() => {
                setCurrentConversation(item.id)
                navigate(`/chat/${item.id}`)
              }}
              style={{
                cursor: 'pointer',
                padding: '8px 12px',
                borderRadius: 8,
                background:
                  String(item.id) === id ? '#e6f4ff' : 'transparent',
                marginBottom: 4,
              }}
              actions={[
                <Popconfirm
                  key="delete"
                  title="确定删除此会话？"
                  onConfirm={(e) => {
                    e?.stopPropagation()
                    handleDelete(item.id)
                  }}
                  onCancel={(e) => e?.stopPropagation()}
                >
                  <Button
                    type="text"
                    size="small"
                    danger
                    icon={<DeleteOutlined />}
                    onClick={(e) => e.stopPropagation()}
                  />
                </Popconfirm>,
              ]}
            >
              <List.Item.Meta
                avatar={<MessageOutlined style={{ fontSize: 16, color: '#1677ff' }} />}
                title={
                  <Text ellipsis style={{ fontSize: 13, maxWidth: 180 }}>
                    {item.title}
                  </Text>
                }
                description={
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    {item.message_count || 0} 条消息
                  </Text>
                }
              />
            </List.Item>
          )}
          style={{ flex: 1, overflow: 'auto' }}
        />
      )}
    </div>
  )
}
