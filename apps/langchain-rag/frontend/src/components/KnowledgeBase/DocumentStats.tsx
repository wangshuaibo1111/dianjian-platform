import { Row, Col, Card, Statistic } from 'antd'
import {
  FileOutlined,
  FileDoneOutlined,
  FileSyncOutlined,
  FileExclamationOutlined,
  HddOutlined,
} from '@ant-design/icons'
import type { DocumentStats as DocStats } from '../../api/documents'

export default function DocumentStats({ stats }: { stats: DocStats }) {
  const cards = [
    {
      title: '文档总数',
      value: stats.total_documents,
      icon: <FileOutlined />,
      color: '#1677ff',
    },
    {
      title: '已就绪',
      value: stats.ready_count,
      icon: <FileDoneOutlined />,
      color: '#52c41a',
    },
    {
      title: '处理中',
      value: stats.pending_count,
      icon: <FileSyncOutlined />,
      color: '#faad14',
    },
    {
      title: '失败',
      value: stats.failed_count,
      icon: <FileExclamationOutlined />,
      color: '#ff4d4f',
    },
  ]

  return (
    <Row gutter={16} style={{ marginBottom: 24 }}>
      {cards.map((card) => (
        <Col xs={12} sm={6} key={card.title}>
          <Card size="small">
            <Statistic
              title={card.title}
              value={card.value}
              prefix={card.icon}
              valueStyle={{ color: card.color }}
            />
          </Card>
        </Col>
      ))}
      <Col xs={12} sm={6}>
        <Card size="small">
          <Statistic
            title="向量总数"
            value={stats.total_chunks}
            prefix={<HddOutlined />}
          />
        </Card>
      </Col>
    </Row>
  )
}
