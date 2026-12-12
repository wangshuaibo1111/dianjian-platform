import { useState, useRef } from 'react'
import { Input, Button, Image } from 'antd'
import { SendOutlined, PictureOutlined, CloseOutlined } from '@ant-design/icons'

interface ChatInputProps {
  onSend: (message: string, images: string[]) => void
  disabled?: boolean
}

export default function ChatInput({ onSend, disabled }: ChatInputProps) {
  const [value, setValue] = useState('')
  const [images, setImages] = useState<string[]>([])
  const fileRef = useRef<HTMLInputElement>(null)

  const handleSend = () => {
    const trimmed = value.trim()
    if ((!trimmed && images.length === 0) || disabled) return
    onSend(trimmed, images)
    setValue('')
    setImages([])
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files
    if (!files) return
    for (const file of Array.from(files)) {
      if (!file.type.startsWith('image/')) continue
      const reader = new FileReader()
      reader.onload = () => {
        const base64 = reader.result as string
        setImages((prev) => [...prev, base64])
      }
      reader.readAsDataURL(file)
    }
    // Reset input so same file can be re-selected
    e.target.value = ''
  }

  const removeImage = (idx: number) => {
    setImages((prev) => prev.filter((_, i) => i !== idx))
  }

  return (
    <div style={{ padding: '12px 20px', borderTop: '1px solid #f0f0f0' }}>
      {/* Image previews */}
      {images.length > 0 && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
          {images.map((img, idx) => (
            <div key={idx} style={{ position: 'relative', width: 60, height: 60 }}>
              <Image
                src={img}
                width={60}
                height={60}
                style={{ objectFit: 'cover', borderRadius: 6 }}
                preview={{ mask: null }}
              />
              <Button
                type="text"
                size="small"
                danger
                icon={<CloseOutlined />}
                onClick={() => removeImage(idx)}
                style={{
                  position: 'absolute',
                  top: -8,
                  right: -8,
                  background: '#fff',
                  borderRadius: '50%',
                  padding: 0,
                  minWidth: 18,
                  height: 18,
                  fontSize: 10,
                }}
              />
            </div>
          ))}
        </div>
      )}

      {/* Input row */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          multiple
          style={{ display: 'none' }}
          onChange={handleFileChange}
        />
        <Button
          icon={<PictureOutlined />}
          onClick={() => fileRef.current?.click()}
          disabled={disabled}
          title="上传图片"
        />
        <Input.TextArea
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              handleSend()
            }
          }}
          placeholder="输入问题，回车发送。支持上传图片..."
          autoSize={{ minRows: 1, maxRows: 5 }}
          disabled={disabled}
          style={{ flex: 1 }}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          onClick={handleSend}
          disabled={disabled || (!value.trim() && images.length === 0)}
          style={{ alignSelf: 'flex-end' }}
        >
          发送
        </Button>
      </div>
    </div>
  )
}
