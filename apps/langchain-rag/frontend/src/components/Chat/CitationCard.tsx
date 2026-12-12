import { Card, Tag, Typography } from 'antd'
import { FileTextOutlined } from '@ant-design/icons'
import type { Citation } from '../../api/conversations'

const { Text, Paragraph } = Typography

export default function CitationCard({ citation }: { citation: Citation }) {
  return (
    <Card
      size="small"
      style={{
        marginTop: 4,
        background: '#fafafa',
        border: '1px solid #f0f0f0',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
        <FileTextOutlined style={{ color: '#1677ff' }} />
        <Text strong style={{ fontSize: 12 }}>
          {citation.document_name}
        </Text>
        <Tag color="blue" style={{ fontSize: 10, lineHeight: '18px' }}>
          相关度: {(citation.score * 100).toFixed(0)}%
        </Tag>
      </div>
      <Paragraph
        ellipsis={{ rows: 3 }}
        style={{ fontSize: 12, color: '#666', margin: 0 }}
      >
        {citation.content_preview}
      </Paragraph>
    </Card>
  )
}
