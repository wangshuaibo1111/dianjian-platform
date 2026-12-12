import { useAuthStore } from '../../stores/authStore'
import { Result, Button } from 'antd'

export default function AdminRoute({ children }: { children: React.ReactNode }) {
  const isAdmin = useAuthStore((s) => s.isAdmin)

  if (!isAdmin) {
    return (
      <Result
        status="403"
        title="403"
        subTitle="抱歉，仅管理员可访问知识库管理页面"
        extra={
          <Button type="primary" onClick={() => window.location.href = '/chat'}>
            返回问答
          </Button>
        }
      />
    )
  }
  return <>{children}</>
}
