import { useEffect, useState, useCallback } from 'react'
import { Typography, Space, Button, message } from 'antd'
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import DocumentTable from '../components/KnowledgeBase/DocumentTable'
import UploadModal from '../components/KnowledgeBase/UploadModal'
import DocumentStats from '../components/KnowledgeBase/DocumentStats'
import { getDocuments, getDocumentStats, type DocumentItem, type DocumentStats as DocStats } from '../api/documents'

const { Title } = Typography

export default function KnowledgeBase() {
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [stats, setStats] = useState<DocStats | null>(null)

  const loadDocuments = useCallback(async () => {
    setLoading(true)
    try {
      const res = await getDocuments(page)
      setDocuments(res.items)
      setTotal(res.total)
    } catch {
      message.error('加载文档列表失败')
    } finally {
      setLoading(false)
    }
  }, [page])

  const loadStats = async () => {
    try {
      const data = await getDocumentStats()
      setStats(data)
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    loadDocuments()
    loadStats()
  }, [loadDocuments])

  return (
    <div style={{ padding: 24, height: '100%', overflow: 'auto' }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 24,
        }}
      >
        <Title level={4} style={{ margin: 0 }}>
          📁 知识库管理
        </Title>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => { loadDocuments(); loadStats(); }}>
            刷新
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setUploadOpen(true)}>
            上传文档
          </Button>
        </Space>
      </div>

      {/* Stats */}
      {stats && <DocumentStats stats={stats} />}

      {/* Document table */}
      <DocumentTable
        documents={documents}
        total={total}
        page={page}
        loading={loading}
        onPageChange={(p) => setPage(p)}
        onRefresh={() => { loadDocuments(); loadStats(); }}
      />

      {/* Upload modal */}
      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onSuccess={() => {
          setUploadOpen(false)
          loadDocuments()
          loadStats()
          message.success('文档上传成功，正在后台处理...')
        }}
      />
    </div>
  )
}
