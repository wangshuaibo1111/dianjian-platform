import { useState } from 'react'
import { DatePicker, Input, Modal, Switch, Typography, Upload, message } from 'antd'
import { InboxOutlined } from '@ant-design/icons'
import type { UploadProps } from 'antd'
import type { Dayjs } from 'dayjs'
import { uploadDocument } from '../../api/documents'

const { Dragger } = Upload

interface UploadModalProps {
  open: boolean
  onClose: () => void
  onSuccess: () => void
}

export default function UploadModal({ open, onClose, onSuccess }: UploadModalProps) {
  const [uploading, setUploading] = useState(false)
  const [docType, setDocType] = useState('general')
  const [version, setVersion] = useState('v1')
  const [effectiveFrom, setEffectiveFrom] = useState<Dayjs | null>(null)
  const [effectiveTo, setEffectiveTo] = useState<Dayjs | null>(null)
  const [isActive, setIsActive] = useState(true)

  const props: UploadProps = {
    name: 'file',
    multiple: false,
    accept: '.pdf,.txt,.md,.csv,.json,.docx,.xlsx',
    showUploadList: true,
    beforeUpload: (file) => {
      const maxSize = 50 * 1024 * 1024 // 50MB
      if (file.size > maxSize) {
        message.error('文件大小不能超过 50MB')
        return false
      }
      return true
    },
    customRequest: async ({ file, onSuccess: onUploadSuccess, onError }) => {
      setUploading(true)
      try {
        const doc = await uploadDocument(file as File, {
          doc_type: docType.trim() || 'general',
          version: version.trim() || 'v1',
          effective_from: effectiveFrom
            ? effectiveFrom.format('YYYY-MM-DDTHH:mm:ss')
            : undefined,
          effective_to: effectiveTo
            ? effectiveTo.format('YYYY-MM-DDTHH:mm:ss')
            : undefined,
          is_active: isActive,
        })
        if (onUploadSuccess) onUploadSuccess(doc)
        onSuccess()
      } catch (err: unknown) {
        const msg =
          (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
        if (onError) onError(new Error(msg || '上传失败'))
        message.error(msg || '上传失败')
      } finally {
        setUploading(false)
      }
    },
  }

  return (
    <Modal
      title="上传文档"
      open={open}
      onCancel={onClose}
      footer={null}
      destroyOnClose
    >
      <div style={{ display: 'grid', gap: 8, marginBottom: 16 }}>
        <Input
          addonBefore="文档类型"
          value={docType}
          onChange={(e) => setDocType(e.target.value)}
          placeholder="refund_policy / logistics / general"
        />
        <Input
          addonBefore="版本"
          value={version}
          onChange={(e) => setVersion(e.target.value)}
          placeholder="v1 / v2 / v3"
        />
        <div style={{ display: 'flex', gap: 8 }}>
          <DatePicker
            showTime
            value={effectiveFrom}
            onChange={setEffectiveFrom}
            placeholder="生效开始（可空）"
            style={{ flex: 1 }}
          />
          <DatePicker
            showTime
            value={effectiveTo}
            onChange={setEffectiveTo}
            placeholder="生效结束（可空）"
            style={{ flex: 1 }}
          />
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Switch checked={isActive} onChange={setIsActive} />
          <Typography.Text type="secondary">
            当前启用（草案/历史版本可关闭）
          </Typography.Text>
        </div>
      </div>
      <Dragger {...props} disabled={uploading}>
        <p className="ant-upload-drag-icon">
          <InboxOutlined />
        </p>
        <p className="ant-upload-text">点击或拖拽文件到此区域上传</p>
        <p className="ant-upload-hint">
          支持 PDF、Word(.docx)、Excel(.xlsx)、CSV、JSON、Markdown(.md)、TXT 格式，单文件不超过 50MB
        </p>
      </Dragger>
    </Modal>
  )
}
