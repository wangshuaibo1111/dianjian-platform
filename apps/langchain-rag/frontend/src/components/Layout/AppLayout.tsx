import { useEffect } from 'react'
import { Outlet, useNavigate, useLocation } from 'react-router-dom'
import { Layout, Menu, Button, Dropdown, Avatar, message } from 'antd'
import {
  MessageOutlined,
  DatabaseOutlined,
  UserOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
} from '@ant-design/icons'
import { useState } from 'react'
import { useAuthStore } from '../../stores/authStore'
import { useChatStore } from '../../stores/chatStore'
import { getMe } from '../../api/auth'
import Sidebar from './Sidebar'

const { Header, Sider, Content } = Layout

export default function AppLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { user, setUser, logout, isAdmin } = useAuthStore()
  const [collapsed, setCollapsed] = useState(false)
  const showSidebar = location.pathname.startsWith('/chat')

  useEffect(() => {
    // Restore user info on mount
    if (!user) {
      getMe()
        .then((u) => {
          setUser(u)
          // Don't reset chat state on page refresh — only on login/logout
        })
        .catch(() => {
          logout()
          navigate('/login')
        })
    }
  }, [])

  const handleLogout = () => {
    logout()
    useChatStore.getState().reset()
    message.success('已退出登录')
    navigate('/login')
  }

  const menuItems = [
    { key: '/chat', icon: <MessageOutlined />, label: '智能问答' },
    ...(isAdmin
      ? [{ key: '/knowledge-base', icon: <DatabaseOutlined />, label: '知识库管理' }]
      : []),
  ]

  const userMenuItems = [
    { key: 'profile', icon: <UserOutlined />, label: '个人中心' },
    { type: 'divider' as const },
    { key: 'logout', icon: <LogoutOutlined />, label: '退出登录', danger: true },
  ]

  return (
    <Layout style={{ height: '100vh' }}>
      <Header
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: '#001529',
          padding: '0 24px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <Button
            type="text"
            icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={() => setCollapsed(!collapsed)}
            style={{ color: '#fff' }}
          />
          <span style={{ color: '#fff', fontSize: 18, fontWeight: 600 }}>
            📚 RAG 知识库问答系统
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Menu
            theme="dark"
            mode="horizontal"
            selectedKeys={[location.pathname]}
            items={menuItems}
            onClick={({ key }) => navigate(key)}
            style={{ flex: 1, minWidth: 0, background: 'transparent' }}
          />
          <Dropdown
            menu={{
              items: userMenuItems,
              onClick: ({ key }) => {
                if (key === 'logout') handleLogout()
                if (key === 'profile') navigate('/profile')
              },
            }}
          >
            <Button type="text" style={{ color: '#fff' }}>
              <Avatar size="small" icon={<UserOutlined />} />
              <span style={{ marginLeft: 8 }}>{user?.username || '用户'}</span>
            </Button>
          </Dropdown>
        </div>
      </Header>

      <Layout>
        {showSidebar && (
          <Sider
            collapsible
            collapsed={collapsed}
            onCollapse={setCollapsed}
            width={300}
            collapsedWidth={0}
            theme="light"
            style={{ borderRight: '1px solid #f0f0f0' }}
          >
            <Sidebar />
          </Sider>
        )}
        <Content style={{ background: '#fff', overflow: 'hidden', position: 'relative' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
