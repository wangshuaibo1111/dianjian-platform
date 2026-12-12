import client from './client'

export interface DocumentItem {
  id: number
  filename: string
  file_type: string
  file_size: number
  status: string
  chunk_count: number
  error_message: string | null
  doc_type?: string
  version?: string
  effective_from?: string | null
  effective_to?: string | null
  is_active?: boolean
  uploaded_by: number
  created_at: string
  updated_at: string
}

export interface DocumentMetadata {
  doc_type?: string
  version?: string
  effective_from?: string | null
  effective_to?: string | null
  is_active?: boolean
}

export interface DocumentListResponse {
  items: DocumentItem[]
  total: number
  page: number
  page_size: number
}

export interface DocumentStats {
  total_documents: number
  total_chunks: number
  total_size: number
  ready_count: number
  pending_count: number
  failed_count: number
}

export async function getDocuments(
  page = 1,
  pageSize = 20,
  status?: string
): Promise<DocumentListResponse> {
  const params: Record<string, string | number> = { page, page_size: pageSize }
  if (status) params.status = status
  const { data } = await client.get('/documents', { params })
  return data
}

export async function uploadDocument(
  file: File,
  metadata: DocumentMetadata = {}
): Promise<DocumentItem> {
  const formData = new FormData()
  formData.append('file', file)
  if (metadata.doc_type) formData.append('doc_type', metadata.doc_type)
  if (metadata.version) formData.append('version', metadata.version)
  if (metadata.effective_from) formData.append('effective_from', metadata.effective_from)
  if (metadata.effective_to) formData.append('effective_to', metadata.effective_to)
  if (metadata.is_active !== undefined) {
    formData.append('is_active', String(metadata.is_active))
  }
  const { data } = await client.post('/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  })
  return data
}

export async function deleteDocument(id: number): Promise<void> {
  await client.delete(`/documents/${id}`)
}

export async function getDocumentStats(): Promise<DocumentStats> {
  const { data } = await client.get('/documents/stats')
  return data
}
