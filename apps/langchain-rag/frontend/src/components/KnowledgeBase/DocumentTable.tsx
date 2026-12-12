import { Table, Tag, Button, Popconfirm, Space } from 'antd'
import { DeleteOutlined, FileOutlined } from '@ant-design/icons'
import dayjs from 'dayjs'
import { deleteDocument, type DocumentItem } from '../../api/documents'

const STATUS_MAP: Record<string, { color: string; label: string }> = {
  pending: { color: 'default', label: '等待处理' },
  parsing: { color: 'processing', label: '解析中' },
  embedding: { color: 'processing', label: '向量化中' },
  ready: { color: 'success', label: '就绪' },
  failed: { color: 'error', label: '失败' },
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

interface DocumentTableProps {
  documents: DocumentItem[]
  total: number
  page: number
  loading: boolean
  onPageChange: (page: number) => void
  onRefresh: () => void
}

export default function DocumentTable({
  documents,
  total,
  page,
  loading,
  onPageChange,
  onRefresh,
}: DocumentTableProps) {
  const columns = [
    {
      title: '文件名',
      dataIndex: 'filename',
      key: 'filename',
      render: (name: string) => (
        <Space>
          <FileOutlined />
          <span>{name}</span>
        </Space>
      ),
    },
    {
      title: '类型',
      dataIndex: 'file_type',
      key: 'file_type',
      width: 80,
      render: (t: string) => <Tag>{t.toUpperCase()}</Tag>,
    },
    {
      title: '大小',
      dataIndex: 'file_size',
      key: 'file_size',
      width: 100,
      render: (s: number) => formatSize(s),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (s: string) => {
        const cfg = STATUS_MAP[s] || { color: 'default', label: s }
        return <Tag color={cfg.color}>{cfg.label}</Tag>
      },
    },
    {
      title: '版本 / 启用',
      key: 'version',
      width: 190,
      render: (_: unknown, record: DocumentItem) => (
        <Space size={4}>
          <Tag color="blue">
            {record.doc_type || 'general'} / {record.version || 'v1'}
          </Tag>
          {record.is_active === false && <Tag>停用</Tag>}
        </Space>
      ),
    },
    {
      title: '生效时间',
      key: 'effective',
      width: 200,
      render: (_: unknown, record: DocumentItem) => {
        if (!record.effective_from) return '—'
        const from = dayjs(record.effective_from).format('YYYY-MM-DD')
        const to = record.effective_to
          ? dayjs(record.effective_to).format('YYYY-MM-DD')
          : '长期'
        return `${from} ~ ${to}`
      },
    },
    {
      title: '向量数',
      dataIndex: 'chunk_count',
      key: 'chunk_count',
      width: 80,
    },
    {
      title: '上传时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 170,
      render: (t: string) => dayjs(t).format('YYYY-MM-DD HH:mm'),
    },
    {
      title: '操作',
      key: 'actions',
      width: 80,
      render: (_: unknown, record: DocumentItem) => (
        <Popconfirm
          title="确定删除此文档？"
          description="文档和对应的向量数据将被一并删除"
          onConfirm={async () => {
            try {
              await deleteDocument(record.id)
              onRefresh()
            } catch {
              // ignore
            }
          }}
        >
          <Button type="text" danger icon={<DeleteOutlined />} size="small" />
        </Popconfirm>
      ),
    },
  ]

  return (
    <Table
      columns={columns}
      dataSource={documents}
      rowKey="id"
      loading={loading}
      scroll={{ x: 1300 }}
      pagination={{
        current: page,
        total,
        pageSize: 20,
        showSizeChanger: false,
        showTotal: (t) => `共 ${t} 个文档`,
        onChange: onPageChange,
      }}
    />
  )
}
