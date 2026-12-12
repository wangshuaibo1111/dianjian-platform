import { useState } from 'react'
import { Form, Input, Button, Card, Typography, message } from 'antd'
import { changePassword } from '../api/auth'

const { Title } = Typography

export default function ProfilePage() {
  const [loading, setLoading] = useState(false)

  const onFinish = async (values: {
    oldPassword: string
    newPassword: string
    confirm: string
  }) => {
    if (values.newPassword !== values.confirm) {
      message.error('两次输入的密码不一致')
      return
    }
    setLoading(true)
    try {
      await changePassword(values.oldPassword, values.newPassword)
      message.success('密码修改成功，请重新登录')
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      message.error(msg || '修改失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ padding: 40, maxWidth: 500, margin: '0 auto', height: '100%', overflow: 'auto' }}>
      <Card>
        <Title level={4} style={{ marginBottom: 24 }}>
          修改密码
        </Title>
        <Form layout="vertical" onFinish={onFinish} size="large">
          <Form.Item
            name="oldPassword"
            rules={[{ required: true, message: '请输入原密码' }]}
          >
            <Input.Password placeholder="原密码" />
          </Form.Item>
          <Form.Item
            name="newPassword"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 6, message: '密码至少6个字符' },
            ]}
          >
            <Input.Password placeholder="新密码（至少6个字符）" />
          </Form.Item>
          <Form.Item
            name="confirm"
            rules={[{ required: true, message: '请确认新密码' }]}
          >
            <Input.Password placeholder="确认新密码" />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" loading={loading} block>
              确认修改
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </div>
  )
}
