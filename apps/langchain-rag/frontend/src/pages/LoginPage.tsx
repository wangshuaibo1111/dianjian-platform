import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { Form, Input, Button, Card, Checkbox, Typography, message } from 'antd'
import { UserOutlined, LockOutlined } from '@ant-design/icons'
import { login } from '../api/auth'
import { useAuthStore } from '../stores/authStore'
import { useChatStore } from '../stores/chatStore'
import {
  setTokens,
  getRememberedUsername,
  setRememberedUsername,
} from '../utils/tokenStorage'

const { Title, Text } = Typography

export default function LoginPage() {
  const [loading, setLoading] = useState(false)
  const [remember, setRemember] = useState(true)
  const navigate = useNavigate()
  const setUser = useAuthStore((s) => s.setUser)

  const onFinish = async (values: { username: string; password: string }) => {
    setLoading(true)
    try {
      const res = await login(values.username, values.password)
      // Use unified token storage — respects "remember me"
      setTokens(res.access_token, res.refresh_token, remember)
      // Save username if remember is checked
      setRememberedUsername(remember ? values.username : '')
      setUser(res.user)
      useChatStore.getState().reset()
      message.success(`欢迎回来，${res.user.username}！`)
      navigate('/chat')
    } catch {
      message.error('用户名或密码错误')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{
        height: '100vh',
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
      }}
    >
      <Card style={{ width: 400, boxShadow: '0 8px 32px rgba(0,0,0,0.18)' }}>
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <Title level={3}>📚 RAG 知识库问答系统</Title>
          <Text type="secondary">用户登录</Text>
        </div>
        <Form
          layout="vertical"
          onFinish={onFinish}
          size="large"
          initialValues={{ username: getRememberedUsername() }}
        >
          <Form.Item name="username" rules={[{ required: true, message: '请输入用户名' }]}>
            <Input prefix={<UserOutlined />} placeholder="用户名" />
          </Form.Item>
          <Form.Item name="password" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password prefix={<LockOutlined />} placeholder="密码" />
          </Form.Item>
          <Form.Item>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Checkbox checked={remember} onChange={(e) => setRemember(e.target.checked)}>
                记住我
              </Checkbox>
            </div>
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" loading={loading} block>
              登录
            </Button>
          </Form.Item>
        </Form>
        <div style={{ textAlign: 'center' }}>
          <Text>还没有账号？</Text>
          <Link to="/register">立即注册</Link>
        </div>
      </Card>
    </div>
  )
}
