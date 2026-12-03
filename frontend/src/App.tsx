import { useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent, type FormEvent, type PointerEvent as ReactPointerEvent } from 'react'
import {
  ArrowLeft,
  ArrowUp,
  ArrowUpDown,
  Archive,
  ArchiveRestore,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Clock3,
  ChevronUp,
  Copy,
  Database,
  Download,
  ExternalLink,
  FileText,
  Folder,
  FolderPlus,
  FolderUp,
  GripVertical,
  LayoutGrid,
  LoaderCircle,
  MessageCircle,
  MoreHorizontal,
  Paperclip,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Pin,
  PinOff,
  Plus,
  RefreshCw,
  Search,
  Settings,
  MessageSquareText,
  Sparkles,
  Square,
  Sun,
  Moon,
  Trash2,
  Terminal,
  Upload,
  Wrench,
  X,
} from 'lucide-react'
import { Message, MessageActions, MessageContent } from './components/prompt-kit/Message'
import { Markdown } from './components/prompt-kit/Markdown'
import { PromptInput, PromptInputAction, PromptInputActions, PromptInputTextarea } from './components/prompt-kit/PromptInput'
import { ChatContainerContent, ChatContainerRoot, ChatContainerScrollAnchor } from './components/prompt-kit/ChatContainer'
import { ScrollButton } from './components/prompt-kit/ScrollButton'
import { FileUpload, FileUploadContent, FileUploadTrigger } from './components/prompt-kit/FileUpload'
import { Button } from './components/ui/button'
import { WorkspaceDeleteDialog } from './components/WorkspaceDeleteDialog'
import { ConversationTimeline } from './components/ConversationTimeline'

type View = 'chat' | 'bases' | 'files' | 'settings'
type AppRoute = { view: View; workspaceId: number | null; folderId: number | null; chunkFileId: number | null; chunkId: string | null }
type Workspace = { id: number; name: string; description?: string; created_at?: string }
type FileItem = { id: number; workspace_id: number; folder_id: number | null; name: string; size: number; status: string; mime_type: string; source: string; created_at: string; updated_at: string }
type Conversation = { id: number; title: string; workspace_id?: number | null; workspace_ids?: number[]; archived?: boolean; pinned?: boolean; created_at?: string; updated_at?: string }
type ConversationAction = { id: number; kind: 'rename' | 'archive' | 'unarchive' | 'pin' | 'unpin' } | null
type Evidence = { chunk_id?: string; file_id?: number | string; workspace_id?: number | string; file_name?: string; page_number?: number; text?: string }
type ToolTrace = { name?: string; arguments?: Record<string, unknown>; result?: string; status?: 'running' | 'completed' | 'failed' | string }
type ProcessStep = { kind: 'thinking' | 'tool'; content?: string; tool_index?: number; tool?: ToolTrace; name?: string; arguments?: Record<string, unknown>; result?: string; status?: ToolTrace['status'] }
type ChatMessage = { id: number; role: 'user' | 'assistant'; content: string; created_at?: string; workspace_ids?: number[] | null; evidence?: Evidence[]; tool_trace?: ToolTrace[]; process_trace?: ProcessStep[] }
type ApiMessage = { id: number; conversation_id: number; role: 'user' | 'assistant'; content: string; created_at?: string; workspace_ids?: number[] | null; metadata_json?: Record<string, unknown> | null }
type ConversationStreamEvent =
  | { type: 'tool_trace'; tool_trace: ToolTrace[] }
  | { type: 'thinking'; content: string }
  | { type: 'answer_delta'; delta: string }
  | { type: 'done'; answer: string; evidence?: Evidence[]; tool_trace?: ToolTrace[]; process_trace?: ProcessStep[]; run_id?: number; workspace_ids?: number[] }
  | { type: 'error'; message: string }
type FolderItem = { id: number; workspace_id: number; name: string; file_count: number; created_at: string; updated_at: string }
type FileDeleteTarget = { files: FileItem[]; workspaceId: number }
type FileFilter = 'all' | 'completed' | 'parsing' | 'failed'
type FileSortBy = 'name' | 'updated_at' | 'size' | 'status'
type FileSortOrder = 'asc' | 'desc'
type ChunkItem = { id: number; chunk_key: string; file_id: number; file_version_id: number; workspace_id: number; text: string; page_number: number | null; section_title: string | null; metadata_json: Record<string, unknown> }
type SettingsSection = 'llm' | 'embedding' | 'prompts' | 'tools'
type ModelKind = 'llm' | 'embedding'
type ModelConfig = { id: number; name: string; kind: ModelKind; base_url: string; api_key: string; model: string; dimension: number | null; config: Record<string, unknown>; enabled: boolean; is_default: boolean; created_at: string; updated_at: string }
type ModelConnectionTest = { ok: boolean; kind: ModelKind; model: string; message: string; latency_ms: number | null; error: string | null }
type PromptConfig = { id: number; name: string; prompt_type: string; content: string; description: string; variables: string[]; enabled: boolean; is_default: boolean; created_at: string; updated_at: string }
type ToolConfig = { name: string; description: string | null; enabled: boolean; config: Record<string, unknown>; created_at: string; updated_at: string }
type ModelForm = { kind: ModelKind; name: string; baseUrl: string; apiKey: string; model: string; dimension: string; temperature: string; maxTokens: string; topP: string; apiFormat: string; queryInputType: string; documentInputType: string; timeout: string; enabled: boolean; isDefault: boolean }
type PromptForm = { name: string; promptType: string; content: string; description: string; variables: string; enabled: boolean; isDefault: boolean }
const INTERNAL_FILE_DRAG_TYPE = 'application/x-knowledge-file'

function getAppRoute(pathname = window.location.pathname): AppRoute {
  const path = pathname.replace(/\/+$/, '') || '/'
  const chunkMatch = path.match(/^\/knowledge_base(?:\/(\d+))?\/file\/(\d+)\/chunk\/([^/]+)$/)
  if (chunkMatch) return { view: 'files', workspaceId: chunkMatch[1] ? Number(chunkMatch[1]) : null, folderId: null, chunkFileId: Number(chunkMatch[2]), chunkId: decodeURIComponent(chunkMatch[3]) }
  const chunkListMatch = path.match(/^\/knowledge_base(?:\/(\d+))?\/file\/(\d+)\/chunks$/)
  if (chunkListMatch) return { view: 'files', workspaceId: chunkListMatch[1] ? Number(chunkListMatch[1]) : null, folderId: null, chunkFileId: Number(chunkListMatch[2]), chunkId: null }
  if (path === '/settings') return { view: 'settings', workspaceId: null, folderId: null, chunkFileId: null, chunkId: null }
  if (path === '/knowledge_base') return { view: 'bases', workspaceId: null, folderId: null, chunkFileId: null, chunkId: null }
  const workspaceMatch = path.match(/^\/knowledge_base\/(\d+)(?:\/folder\/(\d+))?$/)
  if (workspaceMatch) return { view: 'files', workspaceId: Number(workspaceMatch[1]), folderId: workspaceMatch[2] ? Number(workspaceMatch[2]) : null, chunkFileId: null, chunkId: null }
  return { view: 'chat', workspaceId: null, folderId: null, chunkFileId: null, chunkId: null }
}

const emptyModelForm: ModelForm = { kind: 'llm', name: '', baseUrl: '', apiKey: '', model: '', dimension: '1536', temperature: '', maxTokens: '', topP: '', apiFormat: 'openai', queryInputType: 'query', documentInputType: 'document', timeout: '60', enabled: true, isDefault: false }
const emptyPromptForm: PromptForm = { name: '', promptType: 'system', content: '', description: '', variables: '', enabled: true, isDefault: false }
const CHUNK_PAGE_SIZE = 100
const DEFAULT_SIDEBAR_WIDTH = 264
const MIN_SIDEBAR_WIDTH = 210
const MAX_SIDEBAR_WIDTH = 420
const SIDEBAR_COLLAPSE_THRESHOLD = 176

function readStoredSidebarWidth() {
  try {
    const value = Number(window.localStorage.getItem('knowledge-sidebar-width'))
    return Number.isFinite(value) ? Math.min(MAX_SIDEBAR_WIDTH, Math.max(MIN_SIDEBAR_WIDTH, value)) : DEFAULT_SIDEBAR_WIDTH
  } catch {
    return DEFAULT_SIDEBAR_WIDTH
  }
}

function readStoredSidebarOpen() {
  try {
    return window.localStorage.getItem('knowledge-sidebar-open') !== 'false'
  } catch {
    return true
  }
}

function readStoredTheme(): 'light' | 'dark' {
  try {
    return window.localStorage.getItem('knowledge-theme') === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api/v1' + path, init)
  if (!response.ok) {
    const responseText = await response.text()
    let detail = ''
    try {
      const payload = JSON.parse(responseText) as { detail?: string | { msg?: string }[] }
      detail = Array.isArray(payload.detail) ? payload.detail.map(item => item.msg || '').join('；') : payload.detail || ''
    } catch {
      detail = responseText
    }
    throw new Error(detail || `请求失败（${response.status}）`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

async function streamApi(
  path: string,
  init: RequestInit,
  onEvent: (event: ConversationStreamEvent) => void | Promise<void>,
) {
  const response = await fetch('/api/v1' + path, {
    ...init,
    headers: {
      Accept: 'text/event-stream',
      ...(init.headers || {}),
    },
  })
  if (!response.ok) {
    const responseText = await response.text()
    let detail = ''
    try {
      const payload = JSON.parse(responseText) as { detail?: string | { msg?: string }[] }
      detail = Array.isArray(payload.detail) ? payload.detail.map(item => item.msg || '').join('；') : payload.detail || ''
    } catch {
      detail = responseText
    }
    throw new Error(detail || `请求失败（${response.status}）`)
  }
  if (!response.body) throw new Error('浏览器不支持读取 SSE 响应。')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const consumeBlock = async (block: string) => {
    const data = block.split(/\r?\n/)
      .filter(line => line.startsWith('data:'))
      .map(line => line.slice(5).trimStart())
      .join('\n')
    if (!data || data === '[DONE]') return
    let event: ConversationStreamEvent
    try {
      event = JSON.parse(data) as ConversationStreamEvent
    } catch {
      throw new Error('SSE 返回了无法解析的事件。')
    }
    await onEvent(event)
  }

  try {
    let finished = false
    while (!finished) {
      const chunk = await reader.read()
      finished = chunk.done
      buffer += decoder.decode(chunk.value || new Uint8Array(), { stream: !finished })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() || ''
      for (const block of blocks) await consumeBlock(block)
    }
    buffer += decoder.decode()
    if (buffer.trim()) await consumeBlock(buffer)
  } finally {
    reader.releaseLock()
  }
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatDate(value: string) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function formatMessageTime(value?: string) {
  if (!value) return '刚刚'
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function formatShortDate(value: string) {
  if (!value) return '暂无更新'
  return new Date(value).toLocaleDateString('zh-CN', { year: 'numeric', month: 'short', day: 'numeric' })
}

function statusLabel(status: string) {
  return ({ completed: '已索引', indexed: '已索引', uploading: '上传中…', parsing: '解析中…', vectorizing: '建立索引…', processing: '解析中…', pending: '排队中…', failed: '失败', deleting: '准备删除', deleting_index: '删除索引', deleting_storage: '删除文件', deleting_database: '清理数据' } as Record<string, string>)[status] || status
}

const toolNameLabels: Record<string, string> = {
  retrieve_knowledge: '知识库检索',
  get_file_stats: '统计文件信息',
  read_file: '读取文件',
  write_text_file: '写入文件',
  glob: '查找文件',
  grep: '搜索文件',
  bash: '执行命令',
  manage_todos: '管理任务',
  save_memory: '保存记忆',
  delegate_to_agent: '委派 Agent',
}

function toolDisplayName(name?: string) {
  if (!name) return '未知工具'
  return toolNameLabels[name] || name.replace(/[_-]+/g, ' ')
}

function compactToolArguments(argumentsValue?: Record<string, unknown>) {
  if (!argumentsValue || Object.keys(argumentsValue).length === 0) return '无参数'
  try {
    const value = JSON.stringify(argumentsValue)
    return value.length > 180 ? `${value.slice(0, 177)}…` : value
  } catch {
    return '参数不可展示'
  }
}

function parseToolResult(result?: string) {
  if (!result) return null
  try {
    return JSON.parse(result) as unknown
  } catch {
    return result
  }
}

function compactToolResult(result?: string) {
  if (!result) return '等待返回…'
  const parsed = parseToolResult(result)
  if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
    const payload = parsed as Record<string, unknown>
    if (payload.ok === false) return `失败：${String(payload.error || '工具返回失败')}`
    if (payload.total && typeof payload.total === 'object') {
      const total = payload.total as Record<string, unknown>
      if (typeof total.total_files === 'number') {
        return `共 ${total.total_files} 个文件，PDF ${total.pdf_files} 个，未完成索引 ${total.not_indexed_files} 个（按数据库状态）`
      }
    }
    if (Array.isArray(payload.items)) return `返回 ${payload.items.length} 项`
    if (typeof payload.count === 'number') return `返回 ${payload.count} 项`
    if (typeof payload.answer === 'string') return payload.answer
  }
  const text = typeof parsed === 'string' ? parsed : JSON.stringify(parsed)
  return text.length > 180 ? `${text.slice(0, 177)}…` : text
}

function fullToolResult(result?: string) {
  if (!result) return '等待返回…'
  const parsed = parseToolResult(result)
  if (typeof parsed === 'string') return parsed
  try {
    return JSON.stringify(parsed, null, 2)
  } catch {
    return result
  }
}

function toolStatusLabel(status?: string) {
  if (status === 'running') return '调用中'
  if (status === 'failed') return '失败'
  return '已完成'
}

function appendThinkingStep(steps: ProcessStep[], content: string) {
  const value = content.trim()
  if (!value) return steps
  const last = steps[steps.length - 1]
  if (last?.kind === 'thinking' && last.content === value) return steps
  return [...steps, { kind: 'thinking', content: value }]
}

function mergeToolSteps(steps: ProcessStep[], trace: ToolTrace[]) {
  const next = [...steps]
  trace.forEach((tool, index) => {
    const step = { kind: 'tool' as const, tool_index: index, tool }
    const existingIndex = next.findIndex(item => item.kind === 'tool' && item.tool_index === index)
    if (existingIndex === -1) next.push(step)
    else next[existingIndex] = step
  })
  return next
}

function processStepsFromTrace(trace: ToolTrace[]) {
  return trace.flatMap((tool, index): ProcessStep[] => [
    { kind: 'thinking', content: index === 0 ? '正在规划下一步操作。' : '已收到工具结果，正在继续分析。' },
    { kind: 'tool', tool_index: index, tool },
  ])
}

function normalizeProcessTrace(steps: ProcessStep[]) {
  return steps.map(step => {
    if (step.kind !== 'tool' || step.tool) return step
    return {
      kind: 'tool' as const,
      tool_index: step.tool_index,
      tool: {
        name: step.name,
        arguments: step.arguments,
        result: step.result,
        status: step.status,
      },
    }
  })
}

function deletionStatusMessage(status: string) {
  return ({ deleting: '正在准备删除文件…', deleting_index: '正在删除 Elasticsearch / Milvus 索引…', deleting_storage: '正在删除原始文件和历史版本…', deleting_database: '正在清理文件分块和任务记录…' } as Record<string, string>)[status] || '正在删除文件…'
}

function isIndexed(file: FileItem) {
  return file.status === 'completed' || file.status === 'indexed'
}

function fileDisplayName(file: FileItem) {
  return file.name.replace(/\\/g, '/').split('/').pop() || file.name
}

function modelToForm(model: ModelConfig): ModelForm {
  const config = model.config || {}
  return {
    kind: model.kind,
    name: model.name,
    baseUrl: model.base_url || '',
    apiKey: model.api_key || '',
    model: model.model || '',
    dimension: String(model.dimension || 1536),
    temperature: config.temperature == null ? '' : String(config.temperature),
    maxTokens: config.max_tokens == null ? '' : String(config.max_tokens),
    topP: config.top_p == null ? '' : String(config.top_p),
    apiFormat: String(config.api_format || 'openai'),
    queryInputType: String(config.query_input_type || 'query'),
    documentInputType: String(config.document_input_type || 'document'),
    timeout: String(config.timeout || 60),
    enabled: model.enabled,
    isDefault: model.is_default,
  }
}

function promptToForm(prompt: PromptConfig): PromptForm {
  return {
    name: prompt.name,
    promptType: prompt.prompt_type,
    content: prompt.content,
    description: prompt.description || '',
    variables: (prompt.variables || []).join(', '),
    enabled: prompt.enabled,
    isDefault: prompt.is_default,
  }
}

function numberOrNull(value: string) {
  const trimmed = value.trim()
  if (!trimmed) return null
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : null
}

function App() {
  const initialRoute = getAppRoute()
  const [theme, setTheme] = useState<'light' | 'dark'>(readStoredTheme)
  const [view, setView] = useState<View>(initialRoute.view)
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [filesByWorkspace, setFilesByWorkspace] = useState<Record<string, FileItem[]>>({})
  const [foldersByWorkspace, setFoldersByWorkspace] = useState<Record<string, FolderItem[]>>({})
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [sidebarWidth, setSidebarWidth] = useState(readStoredSidebarWidth)
  const [sidebarOpen, setSidebarOpen] = useState(readStoredSidebarOpen)
  const [sidebarResizing, setSidebarResizing] = useState(false)
  const [conversationDialogOpen, setConversationDialogOpen] = useState(false)
  const [editingConversationId, setEditingConversationId] = useState<number | null>(null)
  const [conversationTitle, setConversationTitle] = useState('')
  const [conversationAction, setConversationAction] = useState<ConversationAction>(null)
  const [archivedConversationsOpen, setArchivedConversationsOpen] = useState(false)
  const [workspaceId, setWorkspaceId] = useState<number | null>(initialRoute.workspaceId)
  const [selectedWorkspaceIds, setSelectedWorkspaceIds] = useState<number[]>([])
  const [conversationId, setConversationId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [question, setQuestion] = useState('')
  const [workspaceQuery, setWorkspaceQuery] = useState('')
  const [workspaceDeleteTarget, setWorkspaceDeleteTarget] = useState<Workspace | null>(null)
  const [workspaceDeleteBusy, setWorkspaceDeleteBusy] = useState(false)
  const [workspaceDeleteError, setWorkspaceDeleteError] = useState('')
  const workspaceDeleteLock = useRef(false)
  const [fileQuery, setFileQuery] = useState('')
  const [fileFilter, setFileFilter] = useState<FileFilter>('all')
  const [fileSortBy, setFileSortBy] = useState<FileSortBy>('updated_at')
  const [fileSortOrder, setFileSortOrder] = useState<FileSortOrder>('desc')
  const [currentFolder, setCurrentFolderState] = useState<number | null>(initialRoute.folderId)
  const [chunkTargetFileId, setChunkTargetFileId] = useState<number | null>(initialRoute.chunkFileId)
  const [chunkFocusId, setChunkFocusId] = useState<string | null>(initialRoute.chunkId)
  const [chunkFile, setChunkFile] = useState<FileItem | null>(null)
  const [fileChunks, setFileChunks] = useState<ChunkItem[]>([])
  const [chunksLoading, setChunksLoading] = useState(false)
  const [chunksLoadingMore, setChunksLoadingMore] = useState(false)
  const [chunksHasMore, setChunksHasMore] = useState(false)
  const [chunksOffset, setChunksOffset] = useState(0)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [createDialogOpen, setCreateDialogOpen] = useState(false)
  const [folderDialogOpen, setFolderDialogOpen] = useState(false)
  const [workspaceDialogMode, setWorkspaceDialogMode] = useState<'create' | 'rename'>('create')
  const [folderDialogMode, setFolderDialogMode] = useState<'create' | 'rename'>('create')
  const [editingWorkspaceId, setEditingWorkspaceId] = useState<number | null>(null)
  const [editingFolderId, setEditingFolderId] = useState<number | null>(null)
  const [newWorkspaceName, setNewWorkspaceName] = useState('')
  const [newWorkspaceDescription, setNewWorkspaceDescription] = useState('')
  const [newFolderName, setNewFolderName] = useState('')
  const [folderDeleteTarget, setFolderDeleteTarget] = useState<FolderItem | null>(null)
  const [folderDeleteAction, setFolderDeleteAction] = useState<'folder' | 'files' | null>(null)
  const [folderDeleteVerificationOpen, setFolderDeleteVerificationOpen] = useState(false)
  const [folderDeleteVerification, setFolderDeleteVerification] = useState('')
  const [fileDeleteTarget, setFileDeleteTarget] = useState<FileDeleteTarget | null>(null)
  const [fileDeleteBusy, setFileDeleteBusy] = useState(false)
  const [batchMoveDialogOpen, setBatchMoveDialogOpen] = useState(false)
  const [batchMoveFolderId, setBatchMoveFolderId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingMessages, setLoadingMessages] = useState(false)
  const [importBusy, setImportBusy] = useState(false)
  const [busy, setBusy] = useState(false)
  const [apiOnline, setApiOnline] = useState(false)
  const [notice, setNotice] = useState('')
  const [copiedMessageId, setCopiedMessageId] = useState<number | null>(null)
  const [liveToolTrace, setLiveToolTrace] = useState<ToolTrace[]>([])
  const [liveAnswer, setLiveAnswer] = useState('')
  const [liveProcess, setLiveProcess] = useState<ProcessStep[]>([])
  const [activeEvidenceKey, setActiveEvidenceKey] = useState<string | null>(null)
  const [settingsSection, setSettingsSection] = useState<SettingsSection>('llm')
  const [modelConfigs, setModelConfigs] = useState<ModelConfig[]>([])
  const [promptConfigs, setPromptConfigs] = useState<PromptConfig[]>([])
  const [toolConfigs, setToolConfigs] = useState<ToolConfig[]>([])
  const [settingsLoading, setSettingsLoading] = useState(false)
  const [modelDialogOpen, setModelDialogOpen] = useState(false)
  const [promptDialogOpen, setPromptDialogOpen] = useState(false)
  const [modelDialogMode, setModelDialogMode] = useState<'create' | 'edit'>('create')
  const [promptDialogMode, setPromptDialogMode] = useState<'create' | 'edit'>('create')
  const [editingModelId, setEditingModelId] = useState<number | null>(null)
  const [editingPromptId, setEditingPromptId] = useState<number | null>(null)
  const [modelForm, setModelForm] = useState<ModelForm>(emptyModelForm)
  const [modelTestBusy, setModelTestBusy] = useState(false)
  const [modelTestResult, setModelTestResult] = useState<ModelConnectionTest | null>(null)
  const [testingModelId, setTestingModelId] = useState<number | null>(null)
  const [promptForm, setPromptForm] = useState<PromptForm>(emptyPromptForm)
  const [settingsAction, setSettingsAction] = useState<number | string | null>(null)
  const [draggingFileId, setDraggingFileId] = useState<number | null>(null)
  const [dropFolderId, setDropFolderId] = useState<number | null>(null)
  const [movingFileId, setMovingFileId] = useState<number | null>(null)
  const [reindexingFileId, setReindexingFileId] = useState<number | null>(null)
  const [deletingFileId, setDeletingFileId] = useState<number | null>(null)
  const [selectedFileIds, setSelectedFileIds] = useState<number[]>([])
  const [batchAction, setBatchAction] = useState<'delete' | 'reindex' | 'move' | null>(null)
  const [batchMode, setBatchMode] = useState(false)
  const messageSequence = useRef(0)
  const uploadSequence = useRef(0)
  const chunkRequestSequence = useRef(0)
  const chunkRouteLoadRef = useRef<number | null>(null)
  const chunksLoadingMoreRef = useRef(false)
  const streamAbortControllerRef = useRef<AbortController | null>(null)
  const messageEndRef = useRef<HTMLDivElement>(null)
  const chatWorkspaceIdsRef = useRef<number[] | null>(null)
  const pickerRef = useRef<HTMLDivElement>(null)
  const pickerTriggerRef = useRef<HTMLButtonElement>(null)
  const selectAllFilesRef = useRef<HTMLInputElement>(null)
  const sidebarResizeRef = useRef<{ startX: number; startWidth: number } | null>(null)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      window.localStorage.setItem('knowledge-theme', theme)
    } catch {
      // Local storage is optional; the theme still applies for this session.
    }
  }, [theme])

  useEffect(() => {
    try {
      window.localStorage.setItem('knowledge-sidebar-width', String(sidebarWidth))
    } catch {
      // Local storage is optional; sidebar resizing still works for this session.
    }
  }, [sidebarWidth])

  useEffect(() => {
    try {
      window.localStorage.setItem('knowledge-sidebar-open', String(sidebarOpen))
    } catch {
      // Local storage is optional; sidebar visibility still works for this session.
    }
  }, [sidebarOpen])

  useEffect(() => {
    function handleSidebarPointerMove(event: PointerEvent) {
      const resize = sidebarResizeRef.current
      if (!resize) return
      const nextWidth = resize.startWidth + event.clientX - resize.startX
      if (nextWidth < SIDEBAR_COLLAPSE_THRESHOLD) {
        setSidebarOpen(false)
        return
      }
      setSidebarOpen(true)
      setSidebarWidth(Math.min(MAX_SIDEBAR_WIDTH, Math.max(MIN_SIDEBAR_WIDTH, nextWidth)))
    }

    function stopSidebarResize() {
      if (!sidebarResizeRef.current) return
      sidebarResizeRef.current = null
      setSidebarResizing(false)
    }

    window.addEventListener('pointermove', handleSidebarPointerMove)
    window.addEventListener('pointerup', stopSidebarResize)
    window.addEventListener('pointercancel', stopSidebarResize)
    return () => {
      window.removeEventListener('pointermove', handleSidebarPointerMove)
      window.removeEventListener('pointerup', stopSidebarResize)
      window.removeEventListener('pointercancel', stopSidebarResize)
    }
  }, [])

  const selectedWorkspaces = useMemo(() => workspaces.filter(item => selectedWorkspaceIds.includes(item.id)), [workspaces, selectedWorkspaceIds])
  const selectedWorkspace = useMemo(() => workspaces.find(item => item.id === workspaceId), [workspaces, workspaceId])
  const selectedWorkspaceName = selectedWorkspaceIds.length === 0
    ? ''
    : selectedWorkspaceIds.length === 1
      ? selectedWorkspaces[0]?.name || ''
      : `${selectedWorkspaceIds.length} 个知识库`
  const activeWorkspaceName = chunkFile ? fileDisplayName(chunkFile) : selectedWorkspace?.name || '知识库'
  const selectedConversation = useMemo(() => conversations.find(item => item.id === conversationId), [conversations, conversationId])
  const threadTitle = selectedConversation?.title || '新对话'
  const files = workspaceId === null ? [] : filesByWorkspace[workspaceId] || []
  const folderItems = workspaceId === null ? [] : foldersByWorkspace[workspaceId] || []
  const indexedFiles = files.filter(isIndexed)
  const totalSize = files.reduce((sum, file) => sum + file.size, 0)
  const sortConversations = (left: Conversation, right: Conversation) => {
    const pinOrder = Number(Boolean(right.pinned)) - Number(Boolean(left.pinned))
    if (pinOrder) return pinOrder
    const updatedOrder = new Date(right.updated_at || right.created_at || 0).getTime() - new Date(left.updated_at || left.created_at || 0).getTime()
    return updatedOrder || right.id - left.id
  }
  const activeConversations = useMemo(() => conversations.filter(item => !item.archived).sort(sortConversations), [conversations])
  const archivedConversations = useMemo(() => conversations.filter(item => item.archived).sort(sortConversations), [conversations])
  const totalFileCount = Object.values(filesByWorkspace).reduce((sum, items) => sum + items.length, 0)
  const totalIndexedCount = Object.values(filesByWorkspace).reduce((sum, items) => sum + items.filter(isIndexed).length, 0)
  const totalSizeAll = Object.values(filesByWorkspace).reduce((sum, items) => sum + items.reduce((subtotal, file) => subtotal + file.size, 0), 0)
  const indexPercent = files.length ? Math.round((indexedFiles.length / files.length) * 100) : 0
  const currentFolderItem = useMemo(() => folderItems.find(folder => folder.id === currentFolder), [folderItems, currentFolder])
  const hasProcessingFiles = useMemo(() => files.some(file => ['uploading', 'pending', 'parsing', 'vectorizing', 'processing'].includes(file.status)), [files])

  async function load() {
    setLoading(true)
    try {
      const [healthResult, workspaceResult, conversationResult] = await Promise.allSettled([fetch('/health'), api<Workspace[]>('/workspaces'), api<Conversation[]>('/conversations')])
      setApiOnline(healthResult.status === 'fulfilled' && healthResult.value.ok)
      if (workspaceResult.status === 'rejected') throw workspaceResult.reason
      const nextWorkspaces = workspaceResult.value
      setWorkspaces(nextWorkspaces)
      setConversations(conversationResult.status === 'fulfilled' ? conversationResult.value : [])
      setSelectedWorkspaceIds(previous => {
        const availableIds = nextWorkspaces.map(item => item.id)
        const rememberedIds = chatWorkspaceIdsRef.current
        const nextIds = (rememberedIds ?? (previous.length ? previous : availableIds)).filter(id => availableIds.includes(id))
        chatWorkspaceIdsRef.current = nextIds
        return nextIds
      })
      const nextWorkspaceId = nextWorkspaces.some(item => item.id === workspaceId) ? workspaceId : null
      setWorkspaceId(nextWorkspaceId)
      const results = await Promise.all(nextWorkspaces.map(async workspace => {
        const [nextFiles, nextFolders] = await Promise.all([
          api<FileItem[]>('/files?workspace_id=' + encodeURIComponent(workspace.id)),
          api<FolderItem[]>('/workspaces/' + encodeURIComponent(workspace.id) + '/folders'),
        ])
        return [workspace.id, { files: nextFiles, folders: nextFolders }] as const
      }))
      setFilesByWorkspace(previous => {
        const next = Object.fromEntries(results.map(([id, value]) => [id, value.files])) as Record<string, FileItem[]>
        for (const [id, current] of Object.entries(previous)) {
          const localPending = current.filter(file => file.id < 0)
          if (localPending.length) next[id] = [...(next[id] || []), ...localPending]
        }
        return next
      })
      setFoldersByWorkspace(Object.fromEntries(results.map(([id, value]) => [id, value.folders])))
    } catch (error) {
      setApiOnline(false)
      setNotice(error instanceof Error ? `连接服务失败：${error.message}` : '连接服务失败，请检查后端服务。')
    } finally {
      setLoading(false)
    }
  }

  async function loadSettingsData() {
    setSettingsLoading(true)
    try {
      const [models, prompts, tools] = await Promise.all([
        api<ModelConfig[]>('/settings/models'),
        api<PromptConfig[]>('/settings/prompts'),
        api<ToolConfig[]>('/tools'),
      ])
      setModelConfigs(models)
      setPromptConfigs(prompts)
      setToolConfigs(tools)
      setApiOnline(true)
    } catch (error) {
      setNotice(error instanceof Error ? `加载设置失败：${error.message}` : '加载设置失败，请检查后端服务。')
    } finally {
      setSettingsLoading(false)
    }
  }

  function openCreateModelDialog(kind: ModelKind) {
    setSettingsSection(kind)
    setModelDialogMode('create')
    setEditingModelId(null)
    setModelForm({ ...emptyModelForm, kind })
    setModelTestResult(null)
    setModelDialogOpen(true)
  }

  function openEditModelDialog(model: ModelConfig) {
    setSettingsSection(model.kind)
    setModelDialogMode('edit')
    setEditingModelId(model.id)
    setModelForm(modelToForm(model))
    setModelTestResult(null)
    setModelDialogOpen(true)
  }

  function openCreatePromptDialog() {
    setPromptDialogMode('create')
    setEditingPromptId(null)
    setPromptForm(emptyPromptForm)
    setPromptDialogOpen(true)
  }

  function openEditPromptDialog(prompt: PromptConfig) {
    setPromptDialogMode('edit')
    setEditingPromptId(prompt.id)
    setPromptForm(promptToForm(prompt))
    setPromptDialogOpen(true)
  }

  async function submitModel(event: FormEvent) {
    event.preventDefault()
    setSettingsAction(editingModelId ?? 'new-model')
    setNotice('')
    try {
      const isEmbedding = modelForm.kind === 'embedding'
      const payload = {
        name: modelForm.name.trim(),
        kind: modelForm.kind,
        base_url: modelForm.baseUrl.trim(),
        api_key: modelForm.apiKey.trim(),
        model: modelForm.model.trim(),
        dimension: isEmbedding ? Number(modelForm.dimension) || null : null,
        config: isEmbedding ? {
          api_format: modelForm.apiFormat,
          query_input_type: modelForm.queryInputType.trim() || 'query',
          document_input_type: modelForm.documentInputType.trim() || 'document',
          timeout: Number(modelForm.timeout) || 60,
        } : {
          temperature: numberOrNull(modelForm.temperature),
          max_tokens: numberOrNull(modelForm.maxTokens),
          top_p: numberOrNull(modelForm.topP),
        },
        enabled: modelForm.enabled,
        is_default: modelForm.isDefault,
      }
      const result = await api<ModelConfig>(editingModelId === null ? '/settings/models' : '/settings/models/' + editingModelId, {
        method: editingModelId === null ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      setModelConfigs(previous => {
        const withoutEdited = editingModelId === null ? previous : previous.filter(item => item.id !== result.id)
        const normalized = result.is_default ? withoutEdited.map(item => item.kind === result.kind ? { ...item, is_default: false } : item) : withoutEdited
        return [...normalized, result]
      })
      setModelDialogOpen(false)
      setNotice(`已${editingModelId === null ? '创建' : '更新'}${isEmbedding ? '向量模型' : 'LLM'}配置。`)
      setApiOnline(true)
    } catch (error) {
      setNotice(error instanceof Error ? `保存模型配置失败：${error.message}` : '保存模型配置失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function testModelConnection() {
    if (modelTestBusy || testingModelId !== null || settingsAction !== null) return
    setModelTestBusy(true)
    setModelTestResult(null)
    setNotice('')
    const isEmbedding = modelForm.kind === 'embedding'
    const payload = {
      kind: modelForm.kind,
      base_url: modelForm.baseUrl.trim(),
      api_key: modelForm.apiKey.trim(),
      model: modelForm.model.trim(),
      dimension: isEmbedding ? Number(modelForm.dimension) || null : null,
      config: isEmbedding ? {
        api_format: modelForm.apiFormat,
        query_input_type: modelForm.queryInputType.trim() || 'query',
        document_input_type: modelForm.documentInputType.trim() || 'document',
        timeout: Number(modelForm.timeout) || 60,
      } : {
        temperature: numberOrNull(modelForm.temperature),
        max_tokens: numberOrNull(modelForm.maxTokens),
        top_p: numberOrNull(modelForm.topP),
      },
    }
    try {
      const result = await api<ModelConnectionTest>(editingModelId === null ? '/settings/models/test-connection' : '/settings/models/' + editingModelId + '/test-connection', editingModelId === null ? {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      } : { method: 'POST' })
      setModelTestResult(result)
      setApiOnline(true)
    } catch (error) {
      setModelTestResult({ ok: false, kind: modelForm.kind, model: modelForm.model.trim(), message: '连接测试请求失败', latency_ms: null, error: error instanceof Error ? error.message : '无法完成连接测试。' })
    } finally {
      setModelTestBusy(false)
    }
  }

  async function testSavedModelConnection(model: ModelConfig) {
    if (testingModelId !== null || modelTestBusy || settingsAction !== null) return
    setTestingModelId(model.id)
    setNotice('')
    try {
      const result = await api<ModelConnectionTest>('/settings/models/' + model.id + '/test-connection', { method: 'POST' })
      const latency = result.latency_ms !== null ? ` · ${result.latency_ms.toFixed(0)} ms` : ''
      setNotice(result.ok ? `“${model.name}”连接成功${latency}。` : `“${model.name}”连接失败：${result.error || result.message}`)
      setApiOnline(true)
    } catch (error) {
      setNotice(error instanceof Error ? `“${model.name}”连接测试失败：${error.message}` : `“${model.name}”连接测试失败。`)
    } finally {
      setTestingModelId(null)
    }
  }

  async function deleteModelConfig(model: ModelConfig) {
    if (!window.confirm(`确定删除模型配置“${model.name}”吗？`)) return
    setSettingsAction(`delete-model-${model.id}`)
    try {
      await api<void>('/settings/models/' + model.id, { method: 'DELETE' })
      setModelConfigs(previous => previous.filter(item => item.id !== model.id))
      setNotice('模型配置已删除。')
    } catch (error) {
      setNotice(error instanceof Error ? `删除模型配置失败：${error.message}` : '删除模型配置失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function makeModelDefault(model: ModelConfig) {
    setSettingsAction(`default-model-${model.id}`)
    try {
      const result = await api<ModelConfig>('/settings/models/' + model.id + '/default', { method: 'POST' })
      setModelConfigs(previous => previous.map(item => item.kind === result.kind ? { ...item, is_default: item.id === result.id } : item))
      setNotice(`已将“${model.name}”设为默认${model.kind === 'embedding' ? '向量模型' : 'LLM'}。`)
    } catch (error) {
      setNotice(error instanceof Error ? `切换默认模型失败：${error.message}` : '切换默认模型失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function toggleModelEnabled(model: ModelConfig) {
    setSettingsAction(`toggle-model-${model.id}`)
    try {
      const result = await api<ModelConfig>('/settings/models/' + model.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: !model.enabled }) })
      setModelConfigs(previous => previous.map(item => item.id === result.id ? result : item))
    } catch (error) {
      setNotice(error instanceof Error ? `更新模型状态失败：${error.message}` : '更新模型状态失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function submitPrompt(event: FormEvent) {
    event.preventDefault()
    setSettingsAction(editingPromptId ?? 'new-prompt')
    setNotice('')
    try {
      const payload = {
        name: promptForm.name.trim(),
        prompt_type: promptForm.promptType,
        content: promptForm.content.trim(),
        description: promptForm.description.trim(),
        variables: promptForm.variables.split(',').map(item => item.trim()).filter(Boolean),
        enabled: promptForm.enabled,
        is_default: promptForm.isDefault,
      }
      const result = await api<PromptConfig>(editingPromptId === null ? '/settings/prompts' : '/settings/prompts/' + editingPromptId, {
        method: editingPromptId === null ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      setPromptConfigs(previous => {
        const withoutEdited = editingPromptId === null ? previous : previous.filter(item => item.id !== result.id)
        const normalized = result.is_default ? withoutEdited.map(item => item.prompt_type === result.prompt_type ? { ...item, is_default: false } : item) : withoutEdited
        return [...normalized, result]
      })
      setPromptDialogOpen(false)
      setNotice(`已${editingPromptId === null ? '创建' : '更新'}提示词。`)
    } catch (error) {
      setNotice(error instanceof Error ? `保存提示词失败：${error.message}` : '保存提示词失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function deletePromptConfig(prompt: PromptConfig) {
    if (!window.confirm(`确定删除提示词“${prompt.name}”吗？`)) return
    setSettingsAction(`delete-prompt-${prompt.id}`)
    try {
      await api<void>('/settings/prompts/' + prompt.id, { method: 'DELETE' })
      setPromptConfigs(previous => previous.filter(item => item.id !== prompt.id))
      setNotice('提示词已删除。')
    } catch (error) {
      setNotice(error instanceof Error ? `删除提示词失败：${error.message}` : '删除提示词失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function makePromptDefault(prompt: PromptConfig) {
    setSettingsAction(`default-prompt-${prompt.id}`)
    try {
      const result = await api<PromptConfig>('/settings/prompts/' + prompt.id + '/default', { method: 'POST' })
      setPromptConfigs(previous => previous.map(item => item.prompt_type === result.prompt_type ? { ...item, is_default: item.id === result.id } : item))
      setNotice(`已将“${prompt.name}”设为默认提示词。`)
    } catch (error) {
      setNotice(error instanceof Error ? `切换默认提示词失败：${error.message}` : '切换默认提示词失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function togglePromptEnabled(prompt: PromptConfig) {
    setSettingsAction(`toggle-prompt-${prompt.id}`)
    try {
      const result = await api<PromptConfig>('/settings/prompts/' + prompt.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: !prompt.enabled }) })
      setPromptConfigs(previous => previous.map(item => item.id === result.id ? result : item))
    } catch (error) {
      setNotice(error instanceof Error ? `更新提示词状态失败：${error.message}` : '更新提示词状态失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  async function toggleTool(tool: ToolConfig) {
    setSettingsAction(`toggle-tool-${tool.name}`)
    try {
      const result = await api<ToolConfig>('/tools/' + encodeURIComponent(tool.name), { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: !tool.enabled }) })
      setToolConfigs(previous => previous.map(item => item.name === result.name ? result : item))
    } catch (error) {
      setNotice(error instanceof Error ? `更新工具状态失败：${error.message}` : '更新工具状态失败。')
    } finally {
      setSettingsAction(null)
    }
  }

  useEffect(() => { void load() }, [])
  useEffect(() => {
    function handlePopState() {
      const route = getAppRoute()
      setView(route.view)
      setWorkspaceId(route.workspaceId)
      setCurrentFolderState(route.folderId)
      setPickerOpen(false)
      setBatchMoveDialogOpen(false)
      setBatchMode(false)
      setSelectedFileIds([])
      setFileQuery('')
      setFileFilter('all')
      closeChunkView(false)
      setChunkTargetFileId(route.chunkFileId)
      setChunkFocusId(route.chunkId)
      if (route.view === 'files' && route.workspaceId !== null) {
        void Promise.allSettled([refreshFiles(route.workspaceId), refreshFolders(route.workspaceId)])
      }
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])
  useEffect(() => {
    if (view === 'settings') void loadSettingsData()
  }, [view])
  useEffect(() => { messageEndRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, busy])
  useEffect(() => {
    if (!pickerOpen) return
    function closePicker(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) return
      if (pickerRef.current?.contains(target) || pickerTriggerRef.current?.contains(target)) return
      setPickerOpen(false)
    }
    document.addEventListener('pointerdown', closePicker, true)
    return () => document.removeEventListener('pointerdown', closePicker, true)
  }, [pickerOpen])
  useEffect(() => {
    if (!activeEvidenceKey) return
    function closeEvidence(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Element) || !target.closest('[data-evidence-region="true"]')) setActiveEvidenceKey(null)
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setActiveEvidenceKey(null)
    }
    document.addEventListener('pointerdown', closeEvidence, true)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeEvidence, true)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [activeEvidenceKey])
  useEffect(() => {
    if (workspaceId === null || !hasProcessingFiles) return
    let cancelled = false
    const poll = async () => {
      try {
        await refreshFiles(workspaceId)
        if (!cancelled) await refreshFolders(workspaceId)
      } catch {
        // Keep the current row and status visible if a background refresh briefly fails.
      }
    }
    const timer = window.setInterval(() => void poll(), 1500)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [workspaceId, hasProcessingFiles])

  function navigateTo(pathname: string, replace = false) {
    const normalizedPath = pathname.replace(/\/+$/, '') || '/'
    if (window.location.pathname === normalizedPath && !window.location.search && !window.location.hash) return
    if (replace) window.history.replaceState({}, '', normalizedPath)
    else window.history.pushState({}, '', normalizedPath)
  }

  function beginSidebarResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (window.innerWidth <= 720) return
    event.preventDefault()
    sidebarResizeRef.current = { startX: event.clientX, startWidth: sidebarWidth }
    setSidebarOpen(true)
    setSidebarResizing(true)
  }

  function hideSidebar() {
    sidebarResizeRef.current = null
    setSidebarResizing(false)
    setSidebarOpen(false)
  }

  function showSidebar() {
    setSidebarOpen(true)
  }

  function setCurrentFolder(folderId: number | null) {
    setCurrentFolderState(folderId)
    if (view !== 'files' || workspaceId === null) return
    navigateTo(folderId === null
      ? '/knowledge_base/' + workspaceId
      : '/knowledge_base/' + workspaceId + '/folder/' + folderId)
  }

  function showChat() {
    stopGeneration()
    navigateTo('/chat')
    const availableIds = workspaces.map(item => item.id)
    const nextIds = (chatWorkspaceIdsRef.current ?? availableIds).filter(id => availableIds.includes(id))
    if (availableIds.length || chatWorkspaceIdsRef.current !== null) chatWorkspaceIdsRef.current = nextIds
    setSelectedWorkspaceIds(nextIds)
    setWorkspaceId(nextIds[0] || null)
    setView('chat')
    closeChunkView()
    setPickerOpen(false)
    setBatchMoveDialogOpen(false)
    setBatchMode(false)
    setSelectedFileIds([])
  }

  function showBases() {
    stopGeneration()
    navigateTo('/knowledge_base')
    setView('bases')
    closeChunkView()
    setPickerOpen(false)
    setBatchMoveDialogOpen(false)
    setCurrentFolderState(null)
    setBatchMode(false)
    setSelectedFileIds([])
  }

  function showSettings() {
    stopGeneration()
    navigateTo('/settings')
    setView('settings')
    closeChunkView()
    setPickerOpen(false)
    setBatchMoveDialogOpen(false)
    setCurrentFolderState(null)
    setBatchMode(false)
    setSelectedFileIds([])
  }

  function openCreateWorkspaceDialog() {
    setWorkspaceDialogMode('create')
    setEditingWorkspaceId(null)
    setNewWorkspaceName('')
    setNewWorkspaceDescription('')
    setCreateDialogOpen(true)
  }

  function openRenameWorkspaceDialog(workspace: Workspace) {
    setWorkspaceDialogMode('rename')
    setEditingWorkspaceId(workspace.id)
    setNewWorkspaceName(workspace.name)
    setNewWorkspaceDescription(workspace.description || '')
    setCreateDialogOpen(true)
  }

  function openCreateFolderDialog() {
    setFolderDialogMode('create')
    setEditingFolderId(null)
    setNewFolderName('')
    setFolderDialogOpen(true)
  }

  function openRenameFolderDialog(folder: FolderItem) {
    setFolderDialogMode('rename')
    setEditingFolderId(folder.id)
    setNewFolderName(folder.name)
    setFolderDialogOpen(true)
  }

  function startNewChat() {
    stopGeneration()
    const allWorkspaceIds = workspaces.map(item => item.id)
    if (allWorkspaceIds.length) chatWorkspaceIdsRef.current = allWorkspaceIds
    setSelectedWorkspaceIds(allWorkspaceIds)
    setWorkspaceId(allWorkspaceIds[0] || null)
    showChat()
    setMessages([])
    setLiveToolTrace([])
    setLiveAnswer('')
    setLiveProcess([])
    setQuestion('')
    setConversationId(null)
    setNotice('')
  }

  function updateWorkspaceSelection(ids: number[]) {
    const validIds = new Set(workspaces.map(item => item.id))
    const nextIds = Array.from(new Set(ids)).filter(id => validIds.has(id))
    chatWorkspaceIdsRef.current = nextIds
    setSelectedWorkspaceIds(nextIds)
    setWorkspaceId(nextIds[0] || null)
    setCurrentFolderState(null)
    setNotice('')
  }

  function toggleWorkspace(id: number) {
    updateWorkspaceSelection(selectedWorkspaceIds.includes(id)
      ? selectedWorkspaceIds.filter(item => item !== id)
      : [...selectedWorkspaceIds, id])
  }

  function selectAllWorkspaces() {
    updateWorkspaceSelection(workspaces.map(item => item.id))
  }

  function clearWorkspaceSelection() {
    updateWorkspaceSelection([])
  }

  function openWorkspace(workspace: Workspace) {
    navigateTo('/knowledge_base/' + workspace.id)
    setWorkspaceId(workspace.id)
    setView('files')
    setPickerOpen(false)
    setCurrentFolderState(null)
    setFileQuery('')
    setFileFilter('all')
    setBatchMoveDialogOpen(false)
    setBatchMode(false)
    setSelectedFileIds([])
    if (!filesByWorkspace[workspace.id]) void refreshFiles(workspace.id)
    if (!foldersByWorkspace[workspace.id]) void refreshFolders(workspace.id)
  }

  function openWorkspaceRoot() {
    if (workspaceId === null) return
    navigateTo('/knowledge_base/' + workspaceId)
    setCurrentFolder(null)
    setFileQuery('')
    setFileFilter('all')
    setBatchMoveDialogOpen(false)
    setBatchMode(false)
    setSelectedFileIds([])
  }

  function openWorkspaceFolder(folder: FolderItem) {
    if (workspaceId === null) return
    navigateTo('/knowledge_base/' + workspaceId + '/folder/' + folder.id)
    setCurrentFolder(folder.id)
    setFileQuery('')
    setFileFilter('all')
    setBatchMoveDialogOpen(false)
    setBatchMode(false)
    setSelectedFileIds([])
  }

  function openRenameConversationDialog(conversation: Conversation) {
    if (conversationAction !== null) return
    setEditingConversationId(conversation.id)
    setConversationTitle(conversation.title || '新对话')
    setConversationDialogOpen(true)
  }

  async function submitConversationRename(event: FormEvent) {
    event.preventDefault()
    const targetId = editingConversationId
    const title = conversationTitle.trim()
    if (targetId === null || !title || conversationAction !== null) return
    setConversationAction({ id: targetId, kind: 'rename' })
    setNotice('')
    try {
      const updated = await api<Conversation>('/conversations/' + targetId, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title }),
      })
      setConversations(previous => previous.map(item => item.id === updated.id ? updated : item))
      setConversationDialogOpen(false)
      setEditingConversationId(null)
      setConversationTitle('')
      setNotice(`对话已重命名为“${updated.title}”。`)
      setApiOnline(true)
    } catch (error) {
      setNotice(error instanceof Error ? `重命名对话失败：${error.message}` : '重命名对话失败。')
    } finally {
      setConversationAction(null)
    }
  }

  async function updateConversationState(
    conversation: Conversation,
    patch: { archived?: boolean; pinned?: boolean },
    kind: Exclude<NonNullable<ConversationAction>['kind'], 'rename'>,
    successMessage: string,
  ) {
    if (conversationAction !== null) return
    setConversationAction({ id: conversation.id, kind })
    setNotice('')
    try {
      const updated = await api<Conversation>('/conversations/' + conversation.id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      setConversations(previous => previous.map(item => item.id === updated.id ? updated : item))
      setNotice(successMessage)
      setApiOnline(true)
    } catch (error) {
      setNotice(error instanceof Error ? `更新对话失败：${error.message}` : '更新对话失败。')
    } finally {
      setConversationAction(null)
    }
  }

  function toggleConversationArchived(conversation: Conversation) {
    const archived = !Boolean(conversation.archived)
    void updateConversationState(conversation, { archived }, archived ? 'archive' : 'unarchive', archived ? '对话已归档。' : '对话已移出归档。')
  }

  function toggleConversationPinned(conversation: Conversation) {
    const pinned = !Boolean(conversation.pinned)
    void updateConversationState(conversation, { pinned }, pinned ? 'pin' : 'unpin', pinned ? '对话已置顶。' : '对话已取消置顶。')
  }

  async function openConversation(conversation: Conversation) {
    stopGeneration()
    navigateTo('/chat')
    setConversationId(conversation.id)
    const conversationWorkspaceIds = conversation.workspace_ids?.length
      ? conversation.workspace_ids
      : conversation.workspace_id ? [conversation.workspace_id] : []
    chatWorkspaceIdsRef.current = conversationWorkspaceIds
    setSelectedWorkspaceIds(conversationWorkspaceIds)
    setWorkspaceId(conversationWorkspaceIds[0] || null)
    setView('chat')
    setPickerOpen(false)
    setLiveToolTrace([])
    setLiveAnswer('')
    setLiveProcess([])
    setLoadingMessages(true)
    setNotice('')
    try {
      const result = await api<ApiMessage[]>('/conversations/' + conversation.id + '/messages')
      const latestMessageWithScope = [...result].reverse().find(item => item.workspace_ids !== null && item.workspace_ids !== undefined)
      const restoredWorkspaceIds = latestMessageWithScope ? latestMessageWithScope.workspace_ids || [] : conversationWorkspaceIds
      const availableWorkspaceIds = new Set(workspaces.map(item => item.id))
      const validRestoredWorkspaceIds = restoredWorkspaceIds.filter(id => availableWorkspaceIds.has(id))
      chatWorkspaceIdsRef.current = validRestoredWorkspaceIds
      setSelectedWorkspaceIds(validRestoredWorkspaceIds)
      setWorkspaceId(validRestoredWorkspaceIds[0] || null)
      setMessages(result.map(item => {
        const metadata = item.metadata_json
        const evidence = metadata && Array.isArray(metadata.evidence) ? metadata.evidence as Evidence[] : []
        const toolTrace = metadata && Array.isArray(metadata.tool_trace) ? metadata.tool_trace as ToolTrace[] : []
        const processTrace = metadata && Array.isArray(metadata.process_trace) ? normalizeProcessTrace(metadata.process_trace as ProcessStep[]) : processStepsFromTrace(toolTrace)
        return { id: ++messageSequence.current, role: item.role, content: item.content, created_at: item.created_at, workspace_ids: item.workspace_ids, evidence, tool_trace: toolTrace, process_trace: processTrace }
      }))
    } catch (error) {
      setNotice(error instanceof Error ? `加载对话失败：${error.message}` : '加载对话失败。')
    } finally {
      setLoadingMessages(false)
    }
  }

  async function ask() {
    const content = question.trim()
    if (!content || busy) return
    const messageWorkspaceIds = [...selectedWorkspaceIds]
    const createdAt = new Date().toISOString()
    setBusy(true)
    setNotice('')
    setLiveToolTrace([])
    setLiveAnswer('')
    setLiveProcess([])
    setMessages(previous => [...previous, { id: ++messageSequence.current, role: 'user', content, created_at: createdAt, workspace_ids: messageWorkspaceIds }])
    setQuestion('')
    const abortController = new AbortController()
    streamAbortControllerRef.current = abortController
    try {
      let activeConversationId = conversationId
      if (!activeConversationId) {
        const conversation = await api<Conversation>('/conversations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: content.slice(0, 30), workspace_id: messageWorkspaceIds.length === 1 ? messageWorkspaceIds[0] : null, workspace_ids: messageWorkspaceIds }) })
        activeConversationId = conversation.id
        setConversationId(conversation.id)
        setConversations(previous => [conversation, ...previous])
      }
      let streamedAnswer = ''
      let streamedToolTrace: ToolTrace[] = []
      let streamedProcessTrace: ProcessStep[] = []
      let finalAnswer = ''
      let finalEvidence: Evidence[] = []
      let finalToolTrace: ToolTrace[] = []
      let finalProcessTrace: ProcessStep[] = []
      let finalWorkspaceIds = messageWorkspaceIds
      let completed = false
      await streamApi('/conversations/' + activeConversationId + '/messages/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({ content, workspace_ids: messageWorkspaceIds }),
        signal: abortController.signal,
      }, event => {
        if (event.type === 'tool_trace') {
          streamedToolTrace = event.tool_trace || []
          streamedProcessTrace = mergeToolSteps(streamedProcessTrace, streamedToolTrace)
          setLiveToolTrace(streamedToolTrace)
          setLiveProcess(streamedProcessTrace)
          return
        }
        if (event.type === 'thinking') {
          streamedProcessTrace = appendThinkingStep(streamedProcessTrace, event.content)
          setLiveProcess(streamedProcessTrace)
          return
        }
        if (event.type === 'answer_delta') {
          streamedAnswer += event.delta
          setLiveAnswer(streamedAnswer)
          return
        }
        if (event.type === 'error') throw new Error(event.message)
        if (event.type === 'done') {
          completed = true
          finalAnswer = event.answer || streamedAnswer
          finalEvidence = event.evidence || []
          finalToolTrace = event.tool_trace?.length ? event.tool_trace : streamedToolTrace
          finalProcessTrace = event.process_trace?.length ? normalizeProcessTrace(event.process_trace) : streamedProcessTrace
          finalWorkspaceIds = event.workspace_ids || messageWorkspaceIds
        }
      })
      if (!completed) throw new Error('对话流未正常结束，请重试。')
      setMessages(previous => [...previous, { id: ++messageSequence.current, role: 'assistant', content: finalAnswer, created_at: new Date().toISOString(), workspace_ids: finalWorkspaceIds, evidence: finalEvidence, tool_trace: finalToolTrace, process_trace: finalProcessTrace }])
    } catch (error) {
      if (abortController.signal.aborted) {
        setNotice('已停止本次回答。')
        return
      }
      setMessages(previous => [...previous, { id: ++messageSequence.current, role: 'assistant', content: error instanceof Error ? error.message : '请求失败，请检查后端服务。', created_at: new Date().toISOString() }])
    } finally {
      if (streamAbortControllerRef.current === abortController) streamAbortControllerRef.current = null
      setLiveToolTrace([])
      setLiveAnswer('')
      setLiveProcess([])
      setBusy(false)
    }
  }

  function stopGeneration() {
    const controller = streamAbortControllerRef.current
    if (!controller || controller.signal.aborted) return
    controller.abort()
  }

  async function copyMessage(message: ChatMessage) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(message.content)
      } else {
        const textarea = document.createElement('textarea')
        textarea.value = message.content
        textarea.style.position = 'fixed'
        textarea.style.opacity = '0'
        document.body.appendChild(textarea)
        textarea.select()
        const copied = document.execCommand('copy')
        textarea.remove()
        if (!copied) throw new Error('copy failed')
      }
      setCopiedMessageId(message.id)
      window.setTimeout(() => setCopiedMessageId(current => current === message.id ? null : current), 1800)
    } catch {
      setNotice('复制消息失败，请手动选择文本。')
    }
  }

  const renderMessageActions = (message: ChatMessage) => (
    <div className="message-hover-actions">
      <time dateTime={message.created_at}>{formatMessageTime(message.created_at)}</time>
      <button type="button" title="复制消息" aria-label={copiedMessageId === message.id ? '已复制消息' : '复制消息'} onClick={() => void copyMessage(message)}>
        {copiedMessageId === message.id ? <Check size={14} /> : <Copy size={14} />}
      </button>
    </div>
  )

  const renderProcessTrace = (steps: ProcessStep[], live = false) => {
    if (!steps.length) return null
    return (
      <details open={live ? true : undefined} className={`process-trace ${live ? 'live' : ''}`} aria-label="思考与执行过程">
        <summary className="process-trace-heading">
          <Sparkles size={14} />
          <span>{live ? '思考与执行中' : '查看思考与执行过程'}</span>
          <small>{steps.length} 步</small>
          <ChevronDown size={14} className="process-trace-heading-chevron" />
        </summary>
        <div className="process-trace-list">
          {steps.map((step, index) => step.kind === 'thinking' ? (
            <article key={`thinking-${index}`} className="process-step thinking-step">
              <div className="process-step-heading"><Sparkles size={13} /><strong>思考</strong><span>{step.content}</span></div>
            </article>
          ) : (() => {
            const item = step.tool || {}
            return <article key={`tool-${step.tool_index ?? index}`} className={`process-step tool-step ${item.status === 'running' ? 'running' : ''}`}>
              <div className="process-step-heading">
                <Terminal size={13} />
                <strong>调用 {toolDisplayName(item.name)}</strong>
                <span className={`process-step-status ${item.status === 'running' ? 'running' : ''}`}>{toolStatusLabel(item.status)}</span>
              </div>
              <div className="process-step-line"><span>参数</span><code title={compactToolArguments(item.arguments)}>{compactToolArguments(item.arguments)}</code></div>
              <div className="process-step-line"><span>结果</span><span title={compactToolResult(item.result)}>{compactToolResult(item.result)}</span></div>
              {item.result && <details className="process-result"><summary>查看完整返回</summary><pre>{fullToolResult(item.result)}</pre></details>}
            </article>
          })())}
        </div>
      </details>
    )
  }

  async function submitWorkspace(event: FormEvent) {
    event.preventDefault()
    const name = newWorkspaceName.trim()
    const description = newWorkspaceDescription.trim()
    if (!name) return
    try {
      if (workspaceDialogMode === 'rename' && editingWorkspaceId !== null) {
        const updated = await api<Workspace>('/workspaces/' + editingWorkspaceId, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, description }) })
        setWorkspaces(previous => previous.map(item => item.id === updated.id ? updated : item))
        setCreateDialogOpen(false)
        setEditingWorkspaceId(null)
        setNewWorkspaceName('')
        setNewWorkspaceDescription('')
        setNotice(`知识库“${updated.name}”已更新。`)
      } else {
        const created = await api<Workspace>('/workspaces', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, description }) })
        setWorkspaces(previous => [...previous, created])
        setFilesByWorkspace(previous => ({ ...previous, [created.id]: [] }))
        setFoldersByWorkspace(previous => ({ ...previous, [created.id]: [] }))
        setNewWorkspaceName('')
        setNewWorkspaceDescription('')
        setCreateDialogOpen(false)
        openWorkspace(created)
        setNotice(`知识库“${created.name}”已创建。`)
      }
    } catch (error) {
      setNotice(error instanceof Error ? `${workspaceDialogMode === 'rename' ? '重命名' : '创建'}失败：${error.message}` : `${workspaceDialogMode === 'rename' ? '重命名' : '创建'}知识库失败。`)
    }
  }

  function deleteWorkspace(workspace: Workspace) {
    setWorkspaceDeleteError('')
    setWorkspaceDeleteTarget(workspace)
  }

  async function confirmWorkspaceDelete(name: string) {
    const workspace = workspaceDeleteTarget
    if (!workspace || name !== workspace.name || workspaceDeleteLock.current) return
    workspaceDeleteLock.current = true
    setWorkspaceDeleteBusy(true)
    setWorkspaceDeleteError('')
    try {
      await api<void>('/workspaces/' + workspace.id, { method: 'DELETE' })
      setWorkspaces(previous => previous.filter(item => item.id !== workspace.id))
      setSelectedWorkspaceIds(previous => previous.filter(id => id !== workspace.id))
      if (chatWorkspaceIdsRef.current) chatWorkspaceIdsRef.current = chatWorkspaceIdsRef.current.filter(id => id !== workspace.id)
      setFilesByWorkspace(previous => { const { [workspace.id]: _removed, ...rest } = previous; return rest })
      setFoldersByWorkspace(previous => { const { [workspace.id]: _removed, ...rest } = previous; return rest })
      setConversations(previous => previous.map(item => {
        const itemWorkspaceIds = item.workspace_ids || (item.workspace_id ? [item.workspace_id] : [])
        if (!itemWorkspaceIds.includes(workspace.id)) return item
        return {
          ...item,
          workspace_id: item.workspace_id === workspace.id ? null : item.workspace_id,
          workspace_ids: itemWorkspaceIds.filter(id => id !== workspace.id),
        }
      }))
      if (workspaceId === workspace.id) {
        setWorkspaceId(null)
        setCurrentFolderState(null)
        setConversationId(null)
        setMessages([])
        showBases()
      }
      setNotice(`知识库“${workspace.name}”已删除。`)
      setWorkspaceDeleteTarget(null)
    } catch (error) {
      setWorkspaceDeleteError(error instanceof Error ? `删除知识库失败：${error.message}` : '删除知识库失败，请重试。')
    } finally {
      workspaceDeleteLock.current = false
      setWorkspaceDeleteBusy(false)
    }
  }

  const rootFiles = useMemo(() => files.filter(file => file.folder_id == null), [files])
  const filteredFiles = useMemo(() => {
    const query = fileQuery.trim().toLowerCase()
    const filtered = files.filter(file => {
      const matchesQuery = !query || fileDisplayName(file).toLowerCase().includes(query) || file.mime_type.toLowerCase().includes(query)
      const matchesFilter = fileFilter === 'all' || (fileFilter === 'completed' ? isIndexed(file) : file.status === fileFilter)
      const matchesFolder = currentFolder !== null ? Number(file.folder_id) === currentFolder : file.folder_id == null
      return matchesQuery && matchesFilter && matchesFolder
    })
    return filtered.sort((left, right) => {
      let comparison = 0
      if (fileSortBy === 'name') {
        const leftValue = fileDisplayName(left)
        const rightValue = fileDisplayName(right)
        comparison = leftValue.localeCompare(rightValue, 'zh-CN', { sensitivity: 'base' })
      } else if (fileSortBy === 'size') {
        comparison = left.size - right.size
      } else if (fileSortBy === 'status') {
        comparison = statusLabel(left.status).localeCompare(statusLabel(right.status), 'zh-CN', { sensitivity: 'base' })
      } else {
        comparison = new Date(left[fileSortBy]).getTime() - new Date(right[fileSortBy]).getTime()
      }
      return (fileSortOrder === 'asc' ? comparison : -comparison) || left.id - right.id
    })
  }, [files, fileQuery, fileFilter, currentFolder, fileSortBy, fileSortOrder])
  const selectableFilteredFileIds = useMemo(() => filteredFiles.filter(file => file.id > 0).map(file => file.id), [filteredFiles])
  const selectedVisibleFileIds = useMemo(() => selectedFileIds.filter(id => selectableFilteredFileIds.includes(id)), [selectedFileIds, selectableFilteredFileIds])
  const allVisibleFilesSelected = selectableFilteredFileIds.length > 0 && selectedVisibleFileIds.length === selectableFilteredFileIds.length
  const someVisibleFilesSelected = selectedVisibleFileIds.length > 0 && !allVisibleFilesSelected

  useEffect(() => {
    setSelectedFileIds(previous => {
      const next = previous.filter(id => selectableFilteredFileIds.includes(id))
      return next.length === previous.length && next.every((id, index) => id === previous[index]) ? previous : next
    })
  }, [selectableFilteredFileIds])

  useEffect(() => {
    if (selectAllFilesRef.current) selectAllFilesRef.current.indeterminate = someVisibleFilesSelected
  }, [someVisibleFilesSelected])

  function toggleFileSelection(fileId: number) {
    if (fileId < 1 || batchAction !== null) return
    setSelectedFileIds(previous => previous.includes(fileId) ? previous.filter(id => id !== fileId) : [...previous, fileId])
  }

  function toggleAllVisibleFiles() {
    if (batchAction !== null || !selectableFilteredFileIds.length) return
    setSelectedFileIds(previous => {
      const shouldClear = selectableFilteredFileIds.every(id => previous.includes(id))
      return shouldClear
        ? previous.filter(id => !selectableFilteredFileIds.includes(id))
        : [...new Set([...previous, ...selectableFilteredFileIds])]
    })
  }

  function toggleBatchMode() {
    if (batchAction !== null) return
    if (batchMode) setSelectedFileIds([])
    setBatchMode(previous => !previous)
  }

  function toggleFileSort(field: FileSortBy) {
    if (fileSortBy === field) {
      setFileSortOrder(previous => previous === 'asc' ? 'desc' : 'asc')
      return
    }
    setFileSortBy(field)
    setFileSortOrder(field === 'name' ? 'asc' : 'desc')
  }

  function renderFileSortHeader(label: string, field: FileSortBy) {
    const active = fileSortBy === field
    const SortIcon = active ? (fileSortOrder === 'asc' ? ChevronUp : ChevronDown) : ArrowUpDown
    return <span className={`file-sort-cell file-sort-${field}`}><button className={`file-sort-header ${active ? 'active' : ''}`} type="button" onClick={() => toggleFileSort(field)} aria-label={`按${label}${active && fileSortOrder === 'asc' ? '降序' : '升序'}排序`}><span>{label}</span><SortIcon size={13} aria-hidden="true" /></button></span>
  }

  async function refreshFiles(id = workspaceId) {
    if (id === null) return
    const result = await api<FileItem[]>('/files?workspace_id=' + encodeURIComponent(id))
    setFilesByWorkspace(previous => {
      const serverIds = new Set(result.map(file => file.id))
      const localPending = (previous[id] || []).filter(file => file.id < 0 && !serverIds.has(file.id))
      return { ...previous, [id]: [...result, ...localPending] }
    })
  }

  async function refreshFolders(id = workspaceId) {
    if (id === null) return
    const result = await api<FolderItem[]>('/workspaces/' + encodeURIComponent(id) + '/folders')
    setFoldersByWorkspace(previous => ({ ...previous, [id]: result }))
  }

  async function uploadFiles(selectedFiles: File[]) {
    const targetWorkspaceId = workspaceId
    const targetFolderId = currentFolder
    if (!selectedFiles.length || targetWorkspaceId === null) return
    const pdfFiles = selectedFiles.filter(file => file.name.toLowerCase().endsWith('.pdf'))
    if (!pdfFiles.length) {
      setNotice('当前仅支持 PDF 文件导入。')
      return
    }
    const pendingUploads = pdfFiles.map(file => ({
      file,
      tempId: -(++uploadSequence.current),
      createdAt: new Date().toISOString(),
    }))
    setFilesByWorkspace(previous => ({
      ...previous,
      [targetWorkspaceId]: [
        ...(previous[targetWorkspaceId] || []),
        ...pendingUploads.map(({ file, tempId, createdAt }) => ({
          id: tempId,
          workspace_id: targetWorkspaceId,
          folder_id: targetFolderId,
          name: file.name,
          size: file.size,
          status: 'uploading',
          mime_type: file.type || 'application/pdf',
          source: 'upload',
          created_at: createdAt,
          updated_at: createdAt,
        })),
      ],
    }))
    setNotice(`正在上传 ${pdfFiles.length} 份 PDF…`)

    const folderQuery = targetFolderId === null ? '' : '&folder_id=' + encodeURIComponent(String(targetFolderId))
    const uploadOne = async ({ file, tempId }: (typeof pendingUploads)[number]) => {
      const body = new FormData()
      body.append('upload', file)
      try {
        const uploaded = await api<FileItem>('/files/upload?workspace_id=' + encodeURIComponent(String(targetWorkspaceId)) + folderQuery, {
          method: 'POST',
          headers: { 'Idempotency-Key': crypto.randomUUID() },
          body,
        })
        setFilesByWorkspace(previous => {
          const current = previous[targetWorkspaceId] || []
          const withoutPlaceholders = current.filter(item => item.id !== tempId && item.id !== uploaded.id)
          return { ...previous, [targetWorkspaceId]: [...withoutPlaceholders, uploaded] }
        })
        return { ok: true, error: '' }
      } catch (error) {
        setFilesByWorkspace(previous => ({
          ...previous,
          [targetWorkspaceId]: (previous[targetWorkspaceId] || []).map(item => item.id === tempId ? { ...item, status: 'failed', updated_at: new Date().toISOString() } : item),
        }))
        return { ok: false, error: error instanceof Error ? error.message : '上传失败' }
      }
    }

    const results = await Promise.all(pendingUploads.map(uploadOne))
    try {
      await refreshFolders(targetWorkspaceId)
    } catch {
      // The uploaded file rows are already visible; folder counts can update on the next poll/refresh.
    }
    const failedCount = results.filter(result => !result.ok).length
    if (failedCount === 0) {
      setNotice(`已上传 ${pdfFiles.length} 份 PDF，正在后台建立索引。`)
    } else if (failedCount === pdfFiles.length) {
      setNotice(`${failedCount} 份 PDF 上传失败，请检查文件后重试。`)
    } else {
      setNotice(`已上传 ${pdfFiles.length - failedCount} 份 PDF，另有 ${failedCount} 份上传失败。`)
    }
  }

  async function importDirectory() {
    if (!workspaceId) return
    setImportBusy(true)
    try {
      const result = await api<{ imported: number }>('/files/import-directory?workspace_id=' + encodeURIComponent(workspaceId), { method: 'POST' })
      await refreshFiles(workspaceId)
      await refreshFolders()
      setNotice(result.imported ? `已从导入目录加入 ${result.imported} 份 PDF。` : '导入目录中暂未发现新的 PDF 文件。')
    } catch (error) {
      setNotice(error instanceof Error ? `目录导入失败：${error.message}` : '目录导入失败。')
    } finally {
      setImportBusy(false)
    }
  }

  function requestFileDelete(file: FileItem) {
    if (file.id < 0 || deletingFileId !== null || batchAction !== null || fileDeleteBusy) return
    setFileDeleteTarget({ files: [file], workspaceId: file.workspace_id })
  }

  function requestSelectedFilesDelete() {
    const ids = selectedVisibleFileIds.filter(id => id > 0)
    const targetWorkspaceId = workspaceId
    if (!ids.length || targetWorkspaceId === null || batchAction !== null || deletingFileId !== null || fileDeleteBusy) return
    const targets = files.filter(file => ids.includes(file.id))
    if (!targets.length) return
    setFileDeleteTarget({ files: targets, workspaceId: targetWorkspaceId })
  }

  function deleteFile(file: FileItem) {
    requestFileDelete(file)
  }

  function deleteSelectedFiles() {
    requestSelectedFilesDelete()
  }

  async function performDeleteFile(file: FileItem) {
    if (file.id < 0) return
    setDeletingFileId(file.id)
    setFilesByWorkspace(previous => ({
      ...previous,
      [file.workspace_id]: (previous[file.workspace_id] || []).map(item => item.id === file.id ? { ...item, status: 'deleting' } : item),
    }))
    setNotice('正在准备删除文件…')
    let watching = true
    const watcher = (async () => {
      while (watching) {
        await new Promise(resolve => window.setTimeout(resolve, 350))
        if (!watching) break
        try {
          const current = await api<FileItem>('/files/' + file.id)
          setFilesByWorkspace(previous => ({
            ...previous,
            [current.workspace_id]: (previous[current.workspace_id] || []).map(item => item.id === current.id ? current : item),
          }))
          setNotice(deletionStatusMessage(current.status))
        } catch {
          // The row disappears as soon as the database cleanup commits.
          break
        }
      }
    })()
    try {
      await api('/files/' + file.id, { method: 'DELETE' })
      await refreshFiles(file.workspace_id)
      await refreshFolders(file.workspace_id)
      setSelectedFileIds(previous => previous.filter(id => id !== file.id))
      setNotice(`已删除“${fileDisplayName(file)}”。`)
    } catch (error) {
      setNotice(error instanceof Error ? `删除失败：${error.message}` : '删除文件失败。')
      try {
        await refreshFiles(file.workspace_id)
      } catch {
        // Keep the deletion error visible even if the follow-up refresh fails.
      }
    } finally {
      watching = false
      await watcher
      setDeletingFileId(null)
    }
  }

  async function performDeleteSelectedFiles(ids: number[], targetWorkspaceId: number) {
    if (!ids.length || batchAction !== null || deletingFileId !== null) return
    setBatchAction('delete')
    setFilesByWorkspace(previous => ({
      ...previous,
      [targetWorkspaceId]: (previous[targetWorkspaceId] || []).map(item => ids.includes(item.id) ? { ...item, status: 'deleting' } : item),
    }))
    setNotice(`正在删除 ${ids.length} 个文件…`)
    try {
      const results = await Promise.allSettled(ids.map(id => api<void>('/files/' + id, {
        method: 'DELETE',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
      })))
      const failedCount = results.filter(result => result.status === 'rejected').length
      await refreshFiles(targetWorkspaceId)
      await refreshFolders(targetWorkspaceId)
      setSelectedFileIds([])
      setNotice(failedCount ? `已删除 ${ids.length - failedCount} 个文件，另有 ${failedCount} 个删除失败。` : `已删除 ${ids.length} 个文件。`)
    } catch (error) {
      setNotice(error instanceof Error ? `批量删除失败：${error.message}` : '批量删除失败。')
      try {
        await refreshFiles(targetWorkspaceId)
      } catch {
        // Keep the batch error visible when the follow-up refresh fails.
      }
    } finally {
      setBatchAction(null)
    }
  }

  async function confirmFileDelete() {
    const target = fileDeleteTarget
    if (!target || fileDeleteBusy) return
    setFileDeleteBusy(true)
    try {
      if (target.files.length === 1) {
        await performDeleteFile(target.files[0])
      } else {
        await performDeleteSelectedFiles(target.files.map(file => file.id), target.workspaceId)
      }
      setFileDeleteTarget(null)
    } finally {
      setFileDeleteBusy(false)
    }
  }

  async function openFile(file: FileItem, focusId: string | null = null) {
    if (file.id < 0) return
    const requestId = chunkRequestSequence.current + 1
    chunkRequestSequence.current = requestId
    setChunkTargetFileId(null)
    setChunkFocusId(focusId)
    setWorkspaceId(file.workspace_id)
    setView('files')
    const workspacePath = '/knowledge_base/' + file.workspace_id
    navigateTo(focusId
      ? workspacePath + '/file/' + file.id + '/chunk/' + encodeURIComponent(focusId)
      : workspacePath + '/file/' + file.id + '/chunks')
    setChunkFile(file)
    setFileChunks([])
    setChunksOffset(0)
    setChunksHasMore(false)
    setChunksLoadingMore(false)
    chunksLoadingMoreRef.current = false
    setChunksLoading(true)
    setNotice('')
    try {
      const page = await api<ChunkItem[]>('/files/' + encodeURIComponent(String(file.id)) + '/chunks?offset=0&limit=' + CHUNK_PAGE_SIZE)
      if (chunkRequestSequence.current !== requestId) return
      setFileChunks(page)
      setChunksOffset(page.length)
      setChunksHasMore(page.length === CHUNK_PAGE_SIZE)
      setApiOnline(true)
    } catch (error) {
      if (chunkRequestSequence.current === requestId) setNotice(error instanceof Error ? `加载 Chunk 失败：${error.message}` : '加载 Chunk 失败。')
    } finally {
      if (chunkRequestSequence.current === requestId) setChunksLoading(false)
    }
  }

  async function loadMoreChunks() {
    if (!chunkFile || !chunksHasMore || chunksLoading || chunksLoadingMoreRef.current) return
    const requestId = chunkRequestSequence.current
    const fileId = chunkFile.id
    const offset = chunksOffset
    chunksLoadingMoreRef.current = true
    setChunksLoadingMore(true)
    try {
      const page = await api<ChunkItem[]>('/files/' + encodeURIComponent(String(fileId)) + '/chunks?offset=' + offset + '&limit=' + CHUNK_PAGE_SIZE)
      if (requestId !== chunkRequestSequence.current) return
      setFileChunks(previous => [...previous, ...page])
      setChunksOffset(offset + page.length)
      setChunksHasMore(page.length === CHUNK_PAGE_SIZE)
      setApiOnline(true)
    } catch (error) {
      if (requestId === chunkRequestSequence.current) setNotice(error instanceof Error ? `加载更多 Chunk 失败：${error.message}` : '加载更多 Chunk 失败。')
    } finally {
      chunksLoadingMoreRef.current = false
      if (requestId === chunkRequestSequence.current) setChunksLoadingMore(false)
    }
  }

  function closeChunkView(navigateBack = true) {
    const previousFile = chunkFile
    chunkRequestSequence.current += 1
    chunkRouteLoadRef.current = null
    setChunkTargetFileId(null)
    setChunkFocusId(null)
    setChunkFile(null)
    setFileChunks([])
    setChunksLoading(false)
    setChunksLoadingMore(false)
    setChunksHasMore(false)
    setChunksOffset(0)
    chunksLoadingMoreRef.current = false
    if (navigateBack && window.location.pathname.includes('/file/')) {
      const fallbackWorkspaceId = workspaceId ?? previousFile?.workspace_id ?? null
      navigateTo(fallbackWorkspaceId === null ? '/knowledge_base' : '/knowledge_base/' + fallbackWorkspaceId)
    }
  }

  function openEvidenceChunk(item: Evidence) {
    const fileId = Number(item.file_id)
    const chunkId = item.chunk_id ? String(item.chunk_id) : ''
    const evidenceWorkspaceId = Number(item.workspace_id)
    if (!Number.isInteger(fileId) || fileId <= 0 || !chunkId) {
      setNotice('该引用缺少 Chunk 标识，暂时无法打开。')
      return
    }
    const workspacePath = Number.isInteger(evidenceWorkspaceId) && evidenceWorkspaceId > 0
      ? '/knowledge_base/' + evidenceWorkspaceId
      : '/knowledge_base'
    const targetUrl = workspacePath + '/file/' + fileId + '/chunk/' + encodeURIComponent(chunkId)
    const opened = window.open(targetUrl, '_blank')
    if (!opened) setNotice('新窗口被浏览器拦截，请允许当前页面打开新窗口。')
    setActiveEvidenceKey(null)
  }

  useEffect(() => {
    if (chunkTargetFileId === null || chunkFile || chunksLoading) return
    if (chunkRouteLoadRef.current === chunkTargetFileId) return
    const targetFileId = chunkTargetFileId
    chunkRouteLoadRef.current = targetFileId
    let cancelled = false
    void api<FileItem>('/files/' + encodeURIComponent(String(targetFileId))).then(file => {
      if (!cancelled) void openFile(file, chunkFocusId)
    }).catch(error => {
      if (!cancelled) {
        chunkRouteLoadRef.current = null
        setNotice(error instanceof Error ? `加载文件失败：${error.message}` : '加载文件失败。')
      }
    })
    return () => {
      cancelled = true
      if (chunkRouteLoadRef.current === targetFileId) chunkRouteLoadRef.current = null
    }
  }, [chunkTargetFileId, chunkFile, chunksLoading, chunkFocusId])

  useEffect(() => {
    if (!chunkFile || !chunkFocusId || chunksLoading || !fileChunks.length) return
    const targetIndex = fileChunks.findIndex(chunk => String(chunk.chunk_key) === chunkFocusId || String(chunk.id) === chunkFocusId)
    if (targetIndex < 0) {
      if (chunksHasMore) void loadMoreChunks()
      return
    }
    const targetChunk = fileChunks[targetIndex]
    const frame = window.requestAnimationFrame(() => {
      document.getElementById(`chunk-card-${targetChunk.id || targetIndex}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [chunkFile, fileChunks, chunkFocusId, chunksLoading, chunksHasMore])

  function openFileContent(file: FileItem, pageNumber?: number) {
    if (file.id < 0) return
    openFilePreview(file.id, fileDisplayName(file), pageNumber)
  }

  function openFilePreview(fileId: number, title: string, pageNumber?: number) {
    const previewWindow = window.open('', '_blank')
    if (!previewWindow) {
      setNotice('预览窗口被浏览器拦截，请允许当前页面打开新窗口。')
      return
    }
    const document = previewWindow.document
    previewWindow.opener = null
    document.title = title
    document.head.innerHTML = '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
    const style = document.createElement('style')
    style.textContent = 'html,body{height:100%;margin:0;background:#0f141b;color:#eef1f5;font-family:system-ui,sans-serif}body{display:flex;flex-direction:column}.preview-header{box-sizing:border-box;display:flex;align-items:center;min-height:58px;padding:0 22px;border-bottom:1px solid #2b3540;background:#171d25;font-size:14px}.preview-frame{width:100%;flex:1;border:0;background:#fff}'
    document.head.appendChild(style)
    document.body.innerHTML = ''
    const header = document.createElement('header')
    header.className = 'preview-header'
    header.textContent = title
    const frame = document.createElement('iframe')
    frame.className = 'preview-frame'
    frame.title = title
    const pageAnchor = pageNumber && pageNumber > 0 ? `#page=${Math.floor(pageNumber)}` : ''
    frame.src = '/api/v1/files/' + encodeURIComponent(String(fileId)) + '/content' + pageAnchor
    document.body.append(header, frame)
  }

  async function reindexFile(file: FileItem) {
    if (batchAction !== null || reindexingFileId !== null) return
    setReindexingFileId(file.id)
    setNotice('')
    try {
      const task = await api<{ status: string }>('/files/' + file.id + '/reindex', { method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() } })
      await refreshFiles()
      setNotice(task.status === 'failed' ? `“${fileDisplayName(file)}”重新建立索引失败，请检查任务错误信息。` : `已重新提交“${fileDisplayName(file)}”的索引任务。`)
    } catch (error) {
      setNotice(error instanceof Error ? `重新建立索引失败：${error.message}` : '重新建立索引失败。')
    } finally {
      setReindexingFileId(null)
    }
  }

  async function reindexSelectedFiles() {
    const ids = selectedVisibleFileIds.filter(id => id > 0)
    const targetWorkspaceId = workspaceId
    if (!ids.length || targetWorkspaceId === null || batchAction !== null || reindexingFileId !== null) return
    setBatchAction('reindex')
    setFilesByWorkspace(previous => ({
      ...previous,
      [targetWorkspaceId]: (previous[targetWorkspaceId] || []).map(item => ids.includes(item.id) ? { ...item, status: 'parsing', updated_at: new Date().toISOString() } : item),
    }))
    setNotice(`正在重新解析 ${ids.length} 个文件…`)
    try {
      const results = await Promise.allSettled(ids.map(id => api<{ status: string }>('/files/' + id + '/reindex', {
        method: 'POST',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
      })))
      const failedCount = results.filter(result => result.status === 'rejected' || (result.status === 'fulfilled' && result.value.status === 'failed')).length
      await refreshFiles(targetWorkspaceId)
      setSelectedFileIds([])
      setNotice(failedCount ? `已提交 ${ids.length - failedCount} 个文件，另有 ${failedCount} 个重新解析失败。` : `已提交 ${ids.length} 个文件重新解析。`)
    } catch (error) {
      setNotice(error instanceof Error ? `批量重新解析失败：${error.message}` : '批量重新解析失败。')
      try {
        await refreshFiles(targetWorkspaceId)
      } catch {
        // Keep the batch error visible when the follow-up refresh fails.
      }
    } finally {
      setBatchAction(null)
    }
  }

  function openBatchMoveDialog() {
    if (currentFolder !== null || !folderItems.length || !selectedVisibleFileIds.length || batchAction !== null) return
    setBatchMoveFolderId(folderItems[0]?.id ?? null)
    setBatchMoveDialogOpen(true)
  }

  async function submitBatchMove(event: FormEvent) {
    event.preventDefault()
    const ids = selectedVisibleFileIds.filter(id => id > 0)
    const targetWorkspaceId = workspaceId
    const targetFolderId = batchMoveFolderId
    if (currentFolder !== null || !ids.length || targetWorkspaceId === null || targetFolderId === null || batchAction !== null) return
    const targetFolder = folderItems.find(folder => folder.id === targetFolderId)
    if (!targetFolder) return

    setBatchAction('move')
    setBatchMoveDialogOpen(false)
    const movedAt = new Date().toISOString()
    setFilesByWorkspace(previous => ({
      ...previous,
      [targetWorkspaceId]: (previous[targetWorkspaceId] || []).map(item => ids.includes(item.id) ? { ...item, folder_id: targetFolderId, updated_at: movedAt } : item),
    }))
    setNotice(`正在将 ${ids.length} 个文件移动到“${targetFolder.name}”…`)
    try {
      const results = await Promise.allSettled(ids.map(id => api<FileItem>('/files/' + id + '/folder', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({ folder_id: targetFolderId }),
      })))
      const failedCount = results.filter(result => result.status === 'rejected').length
      await refreshFiles(targetWorkspaceId)
      await refreshFolders(targetWorkspaceId)
      setSelectedFileIds([])
      setNotice(failedCount ? `已移动 ${ids.length - failedCount} 个文件，另有 ${failedCount} 个移动失败。` : `已将 ${ids.length} 个文件移动到“${targetFolder.name}”。`)
    } catch (error) {
      setNotice(error instanceof Error ? `批量移动失败：${error.message}` : '批量移动失败。')
      try {
        await refreshFiles(targetWorkspaceId)
        await refreshFolders(targetWorkspaceId)
      } catch {
        // Keep the batch error visible when the follow-up refresh fails.
      }
    } finally {
      setBatchAction(null)
    }
  }

  async function submitFolder(event: FormEvent) {
    event.preventDefault()
    const name = newFolderName.trim()
    if (!name || workspaceId === null) return
    try {
      if (folderDialogMode === 'rename' && editingFolderId !== null) {
        const updated = await api<FolderItem>('/workspaces/' + workspaceId + '/folders/' + editingFolderId, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) })
        setFoldersByWorkspace(previous => ({ ...previous, [workspaceId]: (previous[workspaceId] || []).map(item => item.id === updated.id ? updated : item) }))
        setFolderDialogOpen(false)
        setEditingFolderId(null)
        setNewFolderName('')
        setNotice(`文件夹已重命名为“${updated.name}”。`)
      } else {
        if (currentFolder !== null) return
        const created = await api<FolderItem>('/workspaces/' + encodeURIComponent(workspaceId) + '/folders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) })
        setFoldersByWorkspace(previous => ({ ...previous, [workspaceId]: [...(previous[workspaceId] || []), created] }))
        setNewFolderName('')
        setFolderDialogOpen(false)
        setNotice(`文件夹“${created.name}”已创建。`)
      }
    } catch (error) {
      setNotice(error instanceof Error ? `${folderDialogMode === 'rename' ? '重命名' : '创建'}文件夹失败：${error.message}` : `${folderDialogMode === 'rename' ? '重命名' : '创建'}文件夹失败。`)
    }
  }

  function deleteFolder(folder: FolderItem) {
    setFolderDeleteTarget(folder)
    setFolderDeleteAction(null)
    setFolderDeleteVerificationOpen(false)
    setFolderDeleteVerification('')
  }

  function openFolderDeleteVerification() {
    if (!folderDeleteTarget || folderDeleteAction !== null) return
    setFolderDeleteVerification('')
    setFolderDeleteVerificationOpen(true)
  }

  function cancelFolderDelete() {
    if (folderDeleteAction !== null) return
    setFolderDeleteTarget(null)
    setFolderDeleteVerificationOpen(false)
  }

  async function confirmFolderDelete(deleteFiles: boolean) {
    const folder = folderDeleteTarget
    if (!folder || folderDeleteAction !== null) return
    if (deleteFiles && folderDeleteVerification.trim() !== folder.name) return
    const targetWorkspaceId = folder.workspace_id
    setFolderDeleteAction(deleteFiles ? 'files' : 'folder')
    try {
      const path = '/workspaces/' + encodeURIComponent(String(targetWorkspaceId)) + '/folders/' + encodeURIComponent(String(folder.id))
      await api<void>(path + '?delete_files=' + String(deleteFiles), { method: 'DELETE' })
      await Promise.all([refreshFiles(targetWorkspaceId), refreshFolders(targetWorkspaceId)])
      if (currentFolder === folder.id) openWorkspaceRoot()
      setFolderDeleteTarget(null)
      setFolderDeleteVerificationOpen(false)
      setNotice(deleteFiles ? `文件夹“${folder.name}”及其中的文件已删除。` : `文件夹“${folder.name}”已删除，文件已移回根目录。`)
    } catch (error) {
      setNotice(error instanceof Error ? `删除文件夹失败：${error.message}` : '删除文件夹失败。')
    } finally {
      setFolderDeleteAction(null)
    }
  }

  async function moveFile(fileId: number, folderId: number | null) {
    const file = files.find(item => item.id === fileId)
    if (!file || (file.folder_id == null ? null : Number(file.folder_id)) === folderId) return
    setMovingFileId(fileId)
    setNotice('')
    try {
      const moved = await api<FileItem>('/files/' + fileId + '/folder', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ folder_id: folderId }) })
      setFilesByWorkspace(previous => ({ ...previous, [moved.workspace_id]: (previous[moved.workspace_id] || []).map(item => item.id === moved.id ? moved : item) }))
      await refreshFolders(moved.workspace_id)
      setNotice(folderId === null ? `已将“${fileDisplayName(file)}”移到根目录。` : `已将“${fileDisplayName(file)}”移入文件夹。`)
    } catch (error) {
      setNotice(error instanceof Error ? `移动失败：${error.message}` : '移动文件失败。')
    } finally {
      setMovingFileId(null)
      setDraggingFileId(null)
      setDropFolderId(null)
    }
  }

  function startDraggingFile(event: DragEvent<HTMLDivElement>, file: FileItem) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData(INTERNAL_FILE_DRAG_TYPE, String(file.id))
    event.dataTransfer.setData('text/plain', String(file.id))
    setDraggingFileId(file.id)
  }

  function handleFolderDragLeave(event: DragEvent<HTMLDivElement>, folderId: number) {
    const relatedTarget = event.relatedTarget
    if (relatedTarget instanceof Node && event.currentTarget.contains(relatedTarget)) return
    setDropFolderId(previous => previous === folderId ? null : previous)
  }

  function handleRootDragOver(event: DragEvent<HTMLButtonElement>) {
    if (draggingFileId === null) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
  }

  function handleRootDrop(event: DragEvent<HTMLButtonElement>) {
    event.preventDefault()
    const fileId = Number(event.dataTransfer.getData(INTERNAL_FILE_DRAG_TYPE) || event.dataTransfer.getData('text/plain') || draggingFileId)
    if (Number.isInteger(fileId)) void moveFile(fileId, null)
  }

  function handleFolderDragOver(event: DragEvent<HTMLElement>, folderId: number) {
    if (draggingFileId === null || movingFileId !== null) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
    setDropFolderId(folderId)
  }

  function handleFolderDrop(event: DragEvent<HTMLElement>, folderId: number) {
    event.preventDefault()
    const fileId = Number(event.dataTransfer.getData(INTERNAL_FILE_DRAG_TYPE) || event.dataTransfer.getData('text/plain') || draggingFileId)
    if (Number.isInteger(fileId)) void moveFile(fileId, folderId)
  }

  const renderConversationItem = (conversation: Conversation) => {
    const archived = Boolean(conversation.archived)
    const busy = conversationAction?.id === conversation.id
    const actionDisabled = conversationAction !== null
    return (
      <div key={conversation.id} className={`history-item ${archived ? 'archived' : ''}`}>
        <button className={`history-link ${conversation.id === conversationId ? 'selected' : ''}`} type="button" onClick={() => void openConversation(conversation)} aria-label={`打开对话：${conversation.title || '新对话'}`}>
          <span className="history-dot" />
          <span className="history-link-title">{conversation.title || '新对话'}</span>
          {conversation.pinned && <Pin size={12} className="history-pin" aria-label="已置顶" />}
        </button>
        <div className="history-actions" aria-label={`对话操作：${conversation.title || '新对话'}`}>
          {busy && <LoaderCircle size={13} className="spin history-action-loading" />}
          <button type="button" title="修改名称" aria-label={`修改名称：${conversation.title || '新对话'}`} disabled={actionDisabled} onClick={() => openRenameConversationDialog(conversation)}><Pencil size={13} /></button>
          <button type="button" title={conversation.pinned ? '取消置顶' : '置顶'} aria-label={`${conversation.pinned ? '取消置顶' : '置顶'}：${conversation.title || '新对话'}`} disabled={actionDisabled} onClick={() => toggleConversationPinned(conversation)}>{conversation.pinned ? <PinOff size={13} /> : <Pin size={13} />}</button>
          <button type="button" title={archived ? '移出归档' : '归档'} aria-label={`${archived ? '移出归档' : '归档'}：${conversation.title || '新对话'}`} disabled={actionDisabled} onClick={() => toggleConversationArchived(conversation)}>{archived ? <ArchiveRestore size={13} /> : <Archive size={13} />}</button>
        </div>
      </div>
    )
  }

  const renderSidebar = () => (
    <aside className="sidebar" style={{ '--sidebar-width': `${sidebarWidth}px` } as CSSProperties}>
      <div className="sidebar-resize-handle" role="separator" aria-label="调整侧边栏宽度" aria-orientation="vertical" onPointerDown={beginSidebarResize} />
      <button className="brand" type="button" onClick={showChat}><span className="brand-mark"><Sparkles size={17} /></span><span className="brand-copy"><strong>知识库工作台</strong><small>Knowledge workspace</small></span><ChevronDown size={15} /></button>
      <button className="new-chat" type="button" onClick={startNewChat}><MessageCircle size={17} /><span>新建对话</span><kbd>⌘ K</kbd></button>
      <nav className="sidebar-nav" aria-label="最近对话"><>{activeConversations.length > 0 && <span className="sidebar-label">最近对话</span>}{activeConversations.slice(0, 7).map(renderConversationItem)}{archivedConversations.length > 0 && <><button className={`archived-toggle ${archivedConversationsOpen ? 'open' : ''}`} type="button" onClick={() => setArchivedConversationsOpen(previous => !previous)} aria-expanded={archivedConversationsOpen}><Archive size={14} /><span>已归档</span><small>{archivedConversations.length}</small><ChevronDown size={13} /></button>{archivedConversationsOpen && archivedConversations.slice(0, 7).map(renderConversationItem)}</>}{loading && <span className="sidebar-loading"><LoaderCircle size={14} className="spin" />正在同步工作区…</span>}</></nav>
      <div className="sidebar-foot"><div className="sidebar-rule" /><button className={`knowledge-entry ${view === 'bases' || view === 'files' ? 'active' : ''}`} type="button" onClick={showBases}><span className="knowledge-entry-icon"><LayoutGrid size={17} /></span><span><strong>知识库</strong><small>资料与文件</small></span><ChevronRight size={15} /></button><button className={`knowledge-entry settings-entry ${view === 'settings' ? 'active' : ''}`} type="button" onClick={showSettings}><span className="knowledge-entry-icon"><Settings size={17} /></span><span><strong>设置</strong><small>模型、提示词、工具</small></span><ChevronRight size={15} /></button></div>
      <button className="sidebar-collapse-floating" type="button" onClick={hideSidebar} aria-label="隐藏侧边栏" title="隐藏侧边栏"><PanelLeftClose size={17} /></button>
    </aside>
  )

  const renderHeader = () => (
    <header className="topbar"><div className="topbar-title">{view === 'files' && <button className="top-back" type="button" aria-label={chunkFile ? '返回文件列表' : '返回知识库'} onClick={chunkFile ? closeChunkView : showBases}><ArrowLeft size={17} /></button>}{view === 'chat' ? <><BookOpen size={17} /><span className="topbar-kicker">Conversation</span><span className="topbar-divider">/</span><strong>{threadTitle}</strong></> : view === 'settings' ? <><Settings size={17} /><span className="topbar-kicker">Settings</span><span className="topbar-divider">/</span><strong>设置</strong></> : <><LayoutGrid size={17} /><span className="topbar-kicker">{view === 'files' ? 'File manager' : 'Library'}</span><span className="topbar-divider">/</span><strong>{view === 'files' ? activeWorkspaceName : '知识库'}</strong></>}</div><div className="top-actions"><span className={`api-status ${apiOnline ? '' : 'offline'}`}><i />{apiOnline ? 'API 在线' : 'API 离线'}</span>{view === 'chat' && <button className="share-button" type="button"><ExternalLink size={14} />分享</button>}{view !== 'chat' && <button className="top-icon" type="button" aria-label="刷新" onClick={() => view === 'settings' ? void loadSettingsData() : void load()}><RefreshCw size={16} /></button>}<button className="theme-toggle" type="button" onClick={() => setTheme(previous => previous === 'light' ? 'dark' : 'light')} aria-label={theme === 'light' ? '切换到暗夜主题' : '切换到白色主题'} title={theme === 'light' ? '切换到暗夜主题' : '切换到白色主题'}><span className="theme-toggle-icon">{theme === 'light' ? <Sun size={16} /> : <Moon size={16} />}</span><span className="theme-toggle-text">{theme === 'light' ? '浅色' : '暗夜'}</span></button><button className="top-icon" type="button" aria-label="更多"><MoreHorizontal size={18} /></button></div></header>
  )

  const renderPicker = () => pickerOpen && (
    <div ref={pickerRef} className="workspace-picker" role="group" aria-label="选择知识库">
      <div className="picker-title"><span>选择知识库</span><small>{selectedWorkspaceIds.length ? `已选 ${selectedWorkspaceIds.length} / ${workspaces.length}` : `${workspaces.length} 个知识库可选`}</small></div>
      <div className="picker-actions"><button type="button" onClick={selectAllWorkspaces} disabled={!workspaces.length}>全选</button><button type="button" onClick={clearWorkspaceSelection} disabled={!selectedWorkspaceIds.length}>清空</button></div>
      {workspaces.map(workspace => {
        const checked = selectedWorkspaceIds.includes(workspace.id)
        return (
          <label key={workspace.id} className={`picker-option ${checked ? 'selected' : ''}`}>
            <input type="checkbox" checked={checked} onChange={() => toggleWorkspace(workspace.id)} />
            <span className="picker-checkbox" aria-hidden="true">{checked && <Check size={13} />}</span>
            <span className="picker-icon"><Database size={15} /></span>
            <span className="picker-copy"><strong>{workspace.name}</strong><small>{workspace.description || '私有资料空间'}</small></span>
          </label>
        )
      })}
      {!workspaces.length && !loading && <div className="picker-empty">暂无知识库，也可以直接与 Agent 对话</div>}
    </div>
  )

  const renderChat = () => (
    <section className="chat-page">
      <ChatContainerRoot className={`conversation ${messages.length ? 'has-messages' : ''}`}>
        <ChatContainerContent className="conversation-content">
          {loadingMessages ? (
            <div className="message-loading"><LoaderCircle size={18} className="spin" />正在加载对话…</div>
          ) : messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-mark"><Sparkles size={23} /></div>
               <span className="eyebrow">AGENT WORKSPACE</span>
               <h1>从问题，到答案。</h1>
               <p>{selectedWorkspaceIds.length === 0 ? '直接向 Agent 提问，按需使用工具。' : 'Agent 会按当前选择调用工具，整理信息并给出答案。'}</p>
               <div className="welcome-prompts">
                 <button type="button" onClick={() => setQuestion('总结资料中的主要内容')}>总结主要内容 <ArrowUp size={14} /></button>
                <button type="button" onClick={() => setQuestion('比较最近上传的几份报告')}>比较几份报告 <ArrowUp size={14} /></button>
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map(message => message.role === 'user' ? (
               <Message key={message.id} id={`message-${message.id}`} className="chat-message user">
                  <div className="user-message-body">
                    <MessageContent className="prompt-kit-message-content">{message.content}</MessageContent>
                    {renderMessageActions(message)}
                  </div>
                </Message>
              ) : (
                <Message key={message.id} id={`message-${message.id}`} className="chat-message assistant">
                  <div className="assistant-body">
                    <div className="assistant-meta"><strong>Agent</strong></div>
                    {(message.process_trace?.length || message.tool_trace?.length) ? renderProcessTrace(message.process_trace?.length ? message.process_trace : processStepsFromTrace(message.tool_trace || [])) : null}
                    <MessageContent markdown className="prompt-kit-message-content">{message.content}</MessageContent>
                    {message.evidence?.length ? (
                      <MessageActions className="prompt-kit-message-actions">
                        <span className="evidence-title">引用来源</span>
                        {message.evidence.map((item, index) => {
                          const evidenceKey = `${item.chunk_id || item.file_id || item.file_name || 'evidence'}-${item.page_number || ''}-${index}`
                          const active = activeEvidenceKey === evidenceKey
                          return (
                            <span key={evidenceKey} className="evidence-item-wrap" data-evidence-region="true">
                              <button className={`evidence-item ${active ? 'active' : ''}`} type="button" onClick={() => setActiveEvidenceKey(active ? null : evidenceKey)} aria-expanded={active} aria-controls={`evidence-preview-${evidenceKey}`} aria-label={`${active ? '收起' : '查看'}引用：${item.file_name || '来源文件'}${item.page_number ? `，第 ${item.page_number} 页` : ''}`}>
                                {item.file_name || '来源文件'}{item.page_number ? ` · 第 ${item.page_number} 页` : ''}<ChevronDown size={12} className={active ? 'evidence-chevron open' : 'evidence-chevron'} />
                              </button>
                              {active && <div id={`evidence-preview-${evidenceKey}`} className="evidence-popover" role="dialog" aria-label="引用 Chunk 内容" onWheel={event => event.stopPropagation()} onTouchMove={event => event.stopPropagation()}>
                                <div className="evidence-popover-head"><span>引用 Chunk</span><button type="button" onClick={() => setActiveEvidenceKey(null)} aria-label="关闭引用卡片"><X size={14} /></button></div>
                                <button type="button" className="evidence-popover-source" onClick={() => openEvidenceChunk(item)} title="在新窗口打开此 Chunk" aria-label={`在新窗口打开 Chunk：${item.file_name || '来源文件'}${item.page_number ? `，第 ${item.page_number} 页` : ''}`}><FileText size={14} /><strong>{item.file_name || '来源文件'}</strong>{item.page_number ? <span>第 {item.page_number} 页</span> : null}<ExternalLink size={13} className="evidence-popover-source-action" /></button>
                                <p>{item.text || '暂无可展示的 Chunk 内容。'}</p>
                              </div>}
                            </span>
                          )
                        })}
                       </MessageActions>
                      ) : null}
                    {renderMessageActions(message)}
                  </div>
                </Message>
              ))}
              {busy && (
                <Message className="chat-message assistant pending">
                  <div className="assistant-body">
                    <div className="assistant-meta"><strong>Agent</strong><span>{liveToolTrace.some(item => item.status === 'running') ? '正在调用工具' : liveToolTrace.length ? '正在生成回答' : '正在准备'}</span></div>
                    {liveProcess.length ? renderProcessTrace(liveProcess, true) : null}
                    {liveAnswer ? <MessageContent markdown className="prompt-kit-message-content live-answer">{liveAnswer}</MessageContent> : <div className="typing"><i /><i /><i /></div>}
                  </div>
                </Message>
              )}
              <ChatContainerScrollAnchor />
              <div ref={messageEndRef} />
            </div>
          )}
        </ChatContainerContent>
        {!loadingMessages && <ConversationTimeline key={conversationId ?? 'new'} messages={messages} />}
        <ScrollButton className="chat-scroll-button" aria-label="滚动到底部" />
      </ChatContainerRoot>
      {notice && <div className="notice"><CircleAlert size={16} />{notice}<button type="button" aria-label="关闭提示" onClick={() => setNotice('')}><X size={15} /></button></div>}
      <section className="composer-area">
        <PromptInput value={question} onValueChange={setQuestion} onSubmit={() => void ask()} isLoading={busy} className="composer">
           <PromptInputTextarea placeholder="向 Agent 提问…" />
          <PromptInputActions className="composer-footer">
            <div className="composer-tools">
               <PromptInputAction tooltip="添加附件" className="tool-button">
                 <Button type="button" variant="ghost" size="icon" className="prompt-kit-action tool-button"><Paperclip size={18} /></Button>
               </PromptInputAction>
               <div className="workspace-picker-anchor">
                 <button ref={pickerTriggerRef} className="knowledge-select" type="button" onClick={() => setPickerOpen(previous => !previous)}><Database size={15} /><span>{selectedWorkspaceIds.length ? selectedWorkspaceName : '选择知识库'}</span><ChevronDown size={13} /></button>
                 {renderPicker()}
               </div>
            </div>
            <div className="composer-submit">
               <span className="enter-label">Enter 发送 · Ctrl+Enter 换行</span>
              <Button type="button" variant="ghost" size="icon" className={`send-button ${busy ? 'stop-button' : ''}`} disabled={!busy && !question.trim()} aria-label={busy ? '停止生成' : '发送'} title={busy ? '停止生成' : '发送'} onClick={() => busy ? stopGeneration() : void ask()}>{busy ? <Square size={12} fill="currentColor" /> : <ArrowUp size={18} />}</Button>
            </div>
          </PromptInputActions>
        </PromptInput>
      </section>
    </section>
  )

  const renderSettings = () => {
    const sectionMeta: Record<SettingsSection, { label: string; description: string; icon: JSX.Element }> = {
      llm: { label: 'LLM', description: '管理对话回答和 Agent 推理使用的语言模型。', icon: <Settings size={18} /> },
      embedding: { label: '向量模型', description: '管理文件解析、向量化和知识库检索使用的模型。', icon: <Database size={18} /> },
      prompts: { label: '提示词', description: '管理 Agent 的角色、回答风格和工作边界。', icon: <MessageSquareText size={18} /> },
      tools: { label: '工具', description: '控制 Agent 可以调用的后端工具。', icon: <Wrench size={18} /> },
    }
    const currentSection = sectionMeta[settingsSection]
    const promptTypeLabel: Record<string, string> = { system: '系统', query: '查询', tool: '工具', custom: '自定义' }

    const renderModelList = (kind: ModelKind) => {
      const models = modelConfigs.filter(item => item.kind === kind)
      if (!models.length) return <div className="settings-empty"><span className="settings-empty-icon"><Database size={20} /></span><strong>还没有{kind === 'embedding' ? '向量模型' : 'LLM'}配置</strong><span>添加一条配置后，可以在这里统一启用、停用或切换默认模型。</span><button className="management-button" type="button" onClick={() => openCreateModelDialog(kind)}><Plus size={16} />新增{kind === 'embedding' ? '向量模型' : 'LLM'}</button></div>
      return <div className="settings-record-list">{models.map(model => <article key={model.id} className={`settings-record-card ${model.is_default ? 'is-default' : ''}`}>
        <div className="settings-record-main"><div className="settings-record-icon"><Database size={19} /></div><div className="settings-record-copy"><div className="settings-record-title"><h3>{model.name}</h3>{model.is_default && <span className="settings-badge accent">默认</span>}{model.enabled ? <span className="settings-badge success">已启用</span> : <span className="settings-badge muted">已停用</span>}</div><p>{model.model || '未填写模型名称'}</p><div className="settings-record-meta"><span>{model.base_url || '未配置服务地址'}</span><span>{model.api_key ? 'API Key 已配置' : '未配置 API Key'}</span>{kind === 'embedding' && <span>维度 {model.dimension || '—'}</span>}</div></div></div>
        <div className="settings-record-actions"><button className="settings-text-action" type="button" disabled={settingsAction !== null || testingModelId !== null} onClick={() => void testSavedModelConnection(model)}>{testingModelId === model.id ? '测试中…' : '测试连接'}</button>{!model.is_default && <button className="settings-text-action" type="button" disabled={settingsAction !== null || testingModelId !== null} onClick={() => void makeModelDefault(model)}>设为默认</button>}<button className="settings-icon-action" type="button" title="编辑配置" aria-label={`编辑模型配置：${model.name}`} disabled={settingsAction !== null || testingModelId !== null} onClick={() => openEditModelDialog(model)}><Pencil size={15} /></button><button className={`model-toggle ${model.enabled ? 'is-on' : ''}`} type="button" role="switch" aria-checked={model.enabled} title={model.enabled ? '点击停用配置' : '点击启用配置'} aria-label={`${model.enabled ? '停用' : '启用'}模型配置：${model.name}`} disabled={settingsAction !== null || testingModelId !== null} onClick={() => void toggleModelEnabled(model)}><span className="model-toggle-track" aria-hidden="true"><span className="model-toggle-thumb" /></span><span>{model.enabled ? '已启用' : '已停用'}</span></button><button className="settings-icon-action danger" type="button" title="删除配置" aria-label={`删除模型配置：${model.name}`} disabled={settingsAction !== null || testingModelId !== null} onClick={() => void deleteModelConfig(model)}><Trash2 size={15} /></button></div>
      </article>)}</div>
    }

    const renderPromptList = () => {
      if (!promptConfigs.length) return <div className="settings-empty"><span className="settings-empty-icon"><MessageSquareText size={20} /></span><strong>还没有提示词</strong><span>为 Agent 创建一组可复用的系统提示词。</span><button className="management-button" type="button" onClick={openCreatePromptDialog}><Plus size={16} />新建提示词</button></div>
      return <div className="settings-record-list">{promptConfigs.map(prompt => <article key={prompt.id} className={`settings-record-card settings-prompt-record ${prompt.is_default ? 'is-default' : ''}`}>
        <div className="settings-record-main"><div className="settings-record-icon"><MessageSquareText size={19} /></div><div className="settings-record-copy"><div className="settings-record-title"><h3>{prompt.name}</h3><span className="settings-badge">{promptTypeLabel[prompt.prompt_type] || prompt.prompt_type}</span>{prompt.is_default && <span className="settings-badge accent">默认</span>}{prompt.enabled ? <span className="settings-badge success">已启用</span> : <span className="settings-badge muted">已停用</span>}</div><p>{prompt.description || '未添加描述'}</p><div className="prompt-preview">{prompt.content || '暂无提示词内容'}</div><div className="settings-record-meta"><span>变量：{prompt.variables?.length ? prompt.variables.join('、') : '无'}</span><span>更新于 {formatDate(prompt.updated_at)}</span></div></div></div>
        <div className="settings-record-actions">{!prompt.is_default && <button className="settings-text-action" type="button" disabled={settingsAction !== null} onClick={() => void makePromptDefault(prompt)}>设为默认</button>}<button className="settings-icon-action" type="button" title="编辑提示词" aria-label={`编辑提示词：${prompt.name}`} disabled={settingsAction !== null} onClick={() => openEditPromptDialog(prompt)}><Pencil size={15} /></button><button className="settings-icon-action" type="button" title={prompt.enabled ? '停用提示词' : '启用提示词'} aria-label={`${prompt.enabled ? '停用' : '启用'}提示词：${prompt.name}`} disabled={settingsAction !== null} onClick={() => void togglePromptEnabled(prompt)}>{prompt.enabled ? '停用' : '启用'}</button><button className="settings-icon-action danger" type="button" title="删除提示词" aria-label={`删除提示词：${prompt.name}`} disabled={settingsAction !== null} onClick={() => void deletePromptConfig(prompt)}><Trash2 size={15} /></button></div>
      </article>)}</div>
    }

    const renderToolList = () => toolConfigs.length ? <div className="settings-record-list">{toolConfigs.map(tool => <article key={tool.name} className="settings-record-card tool-record"><div className="settings-record-main"><div className="settings-record-icon"><Wrench size={19} /></div><div className="settings-record-copy"><div className="settings-record-title"><h3>{tool.name}</h3>{tool.enabled ? <span className="settings-badge success">已启用</span> : <span className="settings-badge muted">已停用</span>}</div><p>{tool.description || '后端注册工具'}</p><div className="settings-record-meta"><span>{Object.keys(tool.config || {}).length ? '已配置参数' : '使用默认参数'}</span><span>更新时间 {formatDate(tool.updated_at)}</span></div></div></div><div className="settings-record-actions"><button className="settings-text-action" type="button" disabled={settingsAction !== null} onClick={() => void toggleTool(tool)}>{tool.enabled ? '停用工具' : '启用工具'}</button></div></article>)}</div> : <div className="settings-empty"><span className="settings-empty-icon"><Wrench size={20} /></span><strong>暂无可用工具</strong><span>后端没有返回已注册的 Agent 工具。</span></div>

    return <section className="settings-page">
      <div className="page-hero settings-hero"><div className="hero-copy"><span className="eyebrow">SETTINGS CENTER</span><h1>设置</h1><p>把模型、提示词和工具拆开管理，配置再多也能快速找到。</p></div><span className="settings-count">{modelConfigs.length + promptConfigs.length + toolConfigs.length} 项配置</span></div>
      <div className="settings-shell">
        <nav className="settings-nav" aria-label="设置分类">{(Object.keys(sectionMeta) as SettingsSection[]).map(section => <button key={section} className={`settings-nav-item ${settingsSection === section ? 'active' : ''}`} type="button" onClick={() => setSettingsSection(section)}><span className="settings-nav-icon">{sectionMeta[section].icon}</span><span><strong>{sectionMeta[section].label}</strong><small>{section === 'llm' ? `${modelConfigs.filter(item => item.kind === 'llm').length} 个配置` : section === 'embedding' ? `${modelConfigs.filter(item => item.kind === 'embedding').length} 个配置` : section === 'prompts' ? `${promptConfigs.length} 个配置` : `${toolConfigs.length} 个工具`}</small></span><ChevronRight size={15} /></button>)}</nav>
        <div className="settings-content"><div className="settings-section-heading"><div className="settings-heading-copy"><span className="settings-section-icon">{currentSection.icon}</span><div><h2>{currentSection.label}</h2><p>{currentSection.description}</p></div></div>{settingsSection === 'llm' && <button className="management-button" type="button" onClick={() => openCreateModelDialog('llm')}><Plus size={16} />新增 LLM</button>}{settingsSection === 'embedding' && <button className="management-button" type="button" onClick={() => openCreateModelDialog('embedding')}><Plus size={16} />新增向量模型</button>}{settingsSection === 'prompts' && <button className="management-button" type="button" onClick={openCreatePromptDialog}><Plus size={16} />新建提示词</button>}</div>
          {settingsLoading ? <div className="settings-empty"><LoaderCircle size={18} className="spin" />正在加载配置…</div> : settingsSection === 'llm' ? renderModelList('llm') : settingsSection === 'embedding' ? renderModelList('embedding') : settingsSection === 'prompts' ? renderPromptList() : renderToolList()}
          {settingsSection === 'embedding' && <p className="settings-note">修改向量模型或维度后，需要重新解析已有文件，才能让旧文件进入新的向量空间。</p>}{settingsSection === 'tools' && <p className="settings-note">工具由后端注册并提供，关闭后 Agent 将不会调用对应工具。</p>}
        </div>
      </div>
      {notice && <div className="notice management-notice"><CircleAlert size={16} />{notice}<button type="button" aria-label="关闭提示" onClick={() => setNotice('')}><X size={15} /></button></div>}
      {modelDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget) setModelDialogOpen(false) }}><form className="create-dialog settings-dialog" onSubmit={submitModel}><button className="modal-close" type="button" aria-label="关闭" onClick={() => setModelDialogOpen(false)}><X size={18} /></button><span className="eyebrow">{modelDialogMode === 'edit' ? 'EDIT MODEL CONFIG' : 'NEW MODEL CONFIG'}</span><h2>{modelDialogMode === 'edit' ? '编辑' : '新增'}{modelForm.kind === 'embedding' ? '向量模型' : 'LLM'}</h2><p>每个模型都可以单独保存，列表中的默认配置会用于对应的运行任务。</p><div className="dialog-grid"><label>配置名称<input required value={modelForm.name} onChange={event => setModelForm(previous => ({ ...previous, name: event.target.value }))} autoFocus placeholder={modelForm.kind === 'embedding' ? '例如：主力向量模型' : '例如：主力对话模型'} /></label><label>模型名称<input required value={modelForm.model} onChange={event => setModelForm(previous => ({ ...previous, model: event.target.value }))} placeholder={modelForm.kind === 'embedding' ? '例如：text-embedding-3-small' : '例如：gpt-4o-mini'} /></label><label className="dialog-field-wide">服务地址<input type="url" value={modelForm.baseUrl} onChange={event => setModelForm(previous => ({ ...previous, baseUrl: event.target.value }))} placeholder="https://api.openai.com/v1" /></label><label className="dialog-field-wide">API Key<input type="password" value={modelForm.apiKey} onChange={event => setModelForm(previous => ({ ...previous, apiKey: event.target.value }))} placeholder="留空表示不修改已有 Key" autoComplete="off" /></label>{modelForm.kind === 'embedding' ? <><label>向量维度<input type="number" min="1" step="1" required value={modelForm.dimension} onChange={event => setModelForm(previous => ({ ...previous, dimension: event.target.value }))} /></label><label>API 格式<select value={modelForm.apiFormat} onChange={event => setModelForm(previous => ({ ...previous, apiFormat: event.target.value }))}><option value="openai">OpenAI</option><option value="cohere">Cohere</option><option value="vllm">vLLM</option></select></label><label>查询输入类型<input value={modelForm.queryInputType} onChange={event => setModelForm(previous => ({ ...previous, queryInputType: event.target.value }))} /></label><label>文档输入类型<input value={modelForm.documentInputType} onChange={event => setModelForm(previous => ({ ...previous, documentInputType: event.target.value }))} /></label><label>请求超时（秒）<input type="number" min="1" step="1" required value={modelForm.timeout} onChange={event => setModelForm(previous => ({ ...previous, timeout: event.target.value }))} /></label></> : <><label>Temperature<input type="number" min="0" max="2" step="0.1" value={modelForm.temperature} onChange={event => setModelForm(previous => ({ ...previous, temperature: event.target.value }))} placeholder="默认" /></label><label>Max tokens<input type="number" min="1" step="1" value={modelForm.maxTokens} onChange={event => setModelForm(previous => ({ ...previous, maxTokens: event.target.value }))} placeholder="默认" /></label><label>Top P<input type="number" min="0.01" max="1" step="0.05" value={modelForm.topP} onChange={event => setModelForm(previous => ({ ...previous, topP: event.target.value }))} placeholder="默认" /></label></>}</div><div className="settings-dialog-options"><label className="settings-check"><input type="checkbox" checked={modelForm.enabled} onChange={event => setModelForm(previous => ({ ...previous, enabled: event.target.checked }))} /><span>启用此配置</span></label><label className="settings-check"><input type="checkbox" checked={modelForm.isDefault} onChange={event => setModelForm(previous => ({ ...previous, isDefault: event.target.checked }))} /><span>设为默认配置</span></label></div>{modelTestResult && <div className={`model-test-result ${modelTestResult.ok ? 'success' : 'failure'}`} role="status" aria-live="polite"><span className="model-test-result-icon">{modelTestResult.ok ? <CircleCheck size={17} /> : <CircleAlert size={17} />}</span><span><strong>{modelTestResult.ok ? '连接成功' : '连接失败'}</strong><small>{modelTestResult.error || modelTestResult.message}{modelTestResult.latency_ms !== null ? ' · ' + modelTestResult.latency_ms.toFixed(0) + ' ms' : ''}</small></span></div>}<div className="dialog-actions"><button className="management-button secondary model-test-button" type="button" disabled={settingsAction !== null || modelTestBusy || testingModelId !== null} onClick={() => void testModelConnection()}>{modelTestBusy ? <><LoaderCircle size={15} className="spin" />测试中…</> : '测试连接'}</button><button className="management-button secondary" type="button" onClick={() => setModelDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={settingsAction !== null || modelTestBusy || testingModelId !== null}>{settingsAction !== null ? '保存中…' : '保存配置'}</button></div></form></div>}
      {promptDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget) setPromptDialogOpen(false) }}><form className="create-dialog settings-dialog settings-prompt-dialog" onSubmit={submitPrompt}><button className="modal-close" type="button" aria-label="关闭" onClick={() => setPromptDialogOpen(false)}><X size={18} /></button><span className="eyebrow">{promptDialogMode === 'edit' ? 'EDIT PROMPT' : 'NEW PROMPT'}</span><h2>{promptDialogMode === 'edit' ? '编辑提示词' : '新建提示词'}</h2><p>提示词会按类型保存，只有启用的配置才会参与 Agent 运行。</p><div className="dialog-grid"><label>提示词名称<input required value={promptForm.name} onChange={event => setPromptForm(previous => ({ ...previous, name: event.target.value }))} autoFocus placeholder="例如：严谨问答" /></label><label>提示词类型<select value={promptForm.promptType} onChange={event => setPromptForm(previous => ({ ...previous, promptType: event.target.value }))}><option value="system">系统</option><option value="query">查询</option><option value="tool">工具</option><option value="custom">自定义</option></select></label><label className="dialog-field-wide">描述信息<input value={promptForm.description} onChange={event => setPromptForm(previous => ({ ...previous, description: event.target.value }))} placeholder="简要说明这组提示词的用途" /></label><label className="dialog-field-wide">变量（用逗号分隔）<input value={promptForm.variables} onChange={event => setPromptForm(previous => ({ ...previous, variables: event.target.value }))} placeholder="例如：context, question" /></label><label className="dialog-field-wide">提示词内容<textarea required rows={10} value={promptForm.content} onChange={event => setPromptForm(previous => ({ ...previous, content: event.target.value }))} placeholder="输入提示词内容…" /></label></div><div className="settings-dialog-options"><label className="settings-check"><input type="checkbox" checked={promptForm.enabled} onChange={event => setPromptForm(previous => ({ ...previous, enabled: event.target.checked }))} /><span>启用此提示词</span></label><label className="settings-check"><input type="checkbox" checked={promptForm.isDefault} onChange={event => setPromptForm(previous => ({ ...previous, isDefault: event.target.checked }))} /><span>设为默认提示词</span></label></div><div className="dialog-actions"><button className="management-button secondary" type="button" onClick={() => setPromptDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={settingsAction !== null}>{settingsAction !== null ? '保存中…' : '保存提示词'}</button></div></form></div>}
    </section>
  }

  const renderBases = () => (
    <section className="management-page">
      <div className="page-hero">
        <div className="hero-copy"><span className="eyebrow">KNOWLEDGE WORKSPACE</span><h1>我的知识库</h1><p>把不同主题的资料放进清晰、可检索的空间。</p></div>
        <button className="management-button" type="button" onClick={openCreateWorkspaceDialog}><Plus size={17} />新建知识库</button>
      </div>
      <div className="management-summary">
        <div className="summary-item featured"><span className="summary-icon"><Database size={17} /></span><span className="summary-label">知识库</span><strong>{workspaces.length}</strong></div>
        <div className="summary-item"><span className="summary-icon"><FileText size={17} /></span><span className="summary-label">全部文件</span><strong>{totalFileCount}</strong></div>
        <div className="summary-item"><span className="summary-icon"><CircleCheck size={17} /></span><span className="summary-label">已建立索引</span><strong>{totalIndexedCount}</strong></div>
        <div className="summary-item"><span className="summary-icon"><Clock3 size={17} /></span><span className="summary-label">占用空间</span><strong>{formatBytes(totalSizeAll)}</strong></div>
      </div>
      <div className="section-heading library-toolbar"><div><h2>知识库列表 <em>{workspaces.length}</em></h2></div><div className="library-toolbar-actions"><label className="library-search"><Search size={16} /><input type="search" aria-label="搜索知识库" placeholder="搜索名称或描述…" value={workspaceQuery} onChange={event => setWorkspaceQuery(event.target.value)} /></label><button type="button" aria-label="刷新知识库列表" onClick={() => void load()}><RefreshCw size={14} /></button></div></div>
      {loading ? (
        <div className="management-empty"><LoaderCircle size={18} className="spin" />正在加载知识库…</div>
      ) : !workspaces.length ? (
        <div className="management-empty"><span className="empty-icon"><Database size={22} /></span><strong>还没有知识库</strong><span>创建一个资料空间，开始整理知识。</span><button className="management-button" type="button" onClick={openCreateWorkspaceDialog}>创建第一个知识库</button></div>
      ) : (
        <div className="knowledge-grid">
          {workspaces.filter(workspace => `${workspace.name} ${workspace.description || ''}`.toLocaleLowerCase().includes(workspaceQuery.trim().toLocaleLowerCase())).map((workspace, index) => {
            const workspaceFiles = filesByWorkspace[workspace.id] || []
            const indexed = workspaceFiles.filter(isIndexed).length
            const updatedAt = workspaceFiles.map(file => file.updated_at).sort().at(-1) || workspace.created_at || ''
            return (
              <article key={workspace.id} className="knowledge-card">
                <div className="knowledge-card-top">
                  <span>{String(index + 1).padStart(2, '0')}</span>
                  <div className="knowledge-card-tools">
                    <button type="button" title="重命名知识库" aria-label={`重命名知识库：${workspace.name}`} onClick={() => openRenameWorkspaceDialog(workspace)}><Pencil size={14} /></button>
                    <button type="button" title="删除知识库" aria-label={`删除知识库：${workspace.name}`} onClick={() => void deleteWorkspace(workspace)}><Trash2 size={14} /></button>
                  </div>
                </div>
                <button className="knowledge-card-main" type="button" onClick={() => openWorkspace(workspace)}>
                  <span className="knowledge-icon"><Database size={20} /></span>
                  <h3 title={workspace.name}>{workspace.name}</h3>
                  <p>{workspace.description || '用于整理和检索的私有资料空间。'}</p>
                  <div className="knowledge-stats"><span><strong>{workspaceFiles.length}</strong> 文件</span><span><strong>{indexed}</strong> 已索引</span></div>
                  <div className="knowledge-index-track" role="img" aria-label={`${workspaceFiles.length ? Math.round(indexed / workspaceFiles.length * 100) : 0}% 文件已索引`}><span style={{ width: `${workspaceFiles.length ? indexed / workspaceFiles.length * 100 : 0}%` }} /></div>
                  <div className="knowledge-card-foot"><span><Clock3 size={13} />最近更新 {formatShortDate(updatedAt)}</span><ChevronRight size={15} /></div>
                </button>
              </article>
            )
          })}
          {workspaceQuery.trim() && !workspaces.some(workspace => `${workspace.name} ${workspace.description || ''}`.toLocaleLowerCase().includes(workspaceQuery.trim().toLocaleLowerCase())) && <div className="library-no-results"><Search size={22} /><strong>没有找到匹配的知识库</strong><span>试试其他名称或描述中的关键词。</span><button className="management-button secondary" type="button" onClick={() => setWorkspaceQuery('')}>清空搜索</button></div>}
        </div>
      )}
    </section>
  )
  const renderChunks = () => {
    if (!chunkFile) return null
    const versionIds = [...new Set(fileChunks.map(chunk => chunk.file_version_id))]
    return <section className="chunk-view-page" onScroll={event => {
      const target = event.currentTarget
      if (target.scrollHeight - target.scrollTop - target.clientHeight < 260) void loadMoreChunks()
    }}>
      <div className="page-hero chunk-page-hero"><div className="hero-copy"><span className="eyebrow">CHUNK VIEWER</span><h1>{fileDisplayName(chunkFile)}</h1><p>{chunkFile.mime_type} · {formatBytes(chunkFile.size)} · {statusLabel(chunkFile.status)}</p></div><div className="chunk-page-actions"><button className="management-button secondary" type="button" onClick={closeChunkView}><ArrowLeft size={16} />返回文件</button><button className="management-button" type="button" disabled={chunkFile.id < 0} onClick={() => openFileContent(chunkFile)}><FileText size={16} />打开文件</button></div></div>
      <div className="chunk-summary"><span><strong>{fileChunks.length}</strong> 个 Chunk</span><span><strong>{versionIds.length || '—'}</strong> 个版本</span>{chunksHasMore && <span className="chunk-summary-hint">继续下滑加载更多</span>}<button type="button" onClick={() => void openFile(chunkFile)}><RefreshCw size={14} />刷新 Chunk</button></div>
      {chunksLoading ? <div className="file-empty"><LoaderCircle size={18} className="spin" />正在加载 Chunk…</div> : fileChunks.length ? <div className="chunk-list">{fileChunks.map((chunk, index) => {
        const focused = chunkFocusId !== null && (String(chunk.chunk_key) === chunkFocusId || String(chunk.id) === chunkFocusId)
        return <article id={`chunk-card-${chunk.id || index}`} key={chunk.id || chunk.chunk_key} className={`chunk-card ${focused ? 'is-focused' : ''}`}><div className="chunk-card-head"><span className="chunk-index">#{String(index + 1).padStart(2, '0')}</span><div className="chunk-card-labels">{focused && <span className="chunk-focus-label">当前引用</span>}{chunk.page_number !== null && <span>第 {chunk.page_number} 页</span>}{chunk.section_title && <span>{chunk.section_title}</span>}</div></div><Markdown className="chunk-markdown">{chunk.text || '该 Chunk 没有文本内容。'}</Markdown><div className="chunk-card-meta"><span>Chunk ID：{chunk.chunk_key || chunk.id}</span><span>版本 {chunk.file_version_id}</span></div></article>
      })}</div> : <div className="file-empty"><span className="empty-icon"><FileText size={22} /></span><strong>暂时没有可展示的 Chunk</strong><span>{isIndexed(chunkFile) ? '该文件当前没有持久化的文本块。' : '文件还在解析或索引中，完成后刷新即可查看 Chunk。'}</span></div>}
      {chunksLoadingMore && <div className="chunk-load-more"><LoaderCircle size={16} className="spin" />正在加载更多 Chunk…</div>}
      {!chunksLoading && fileChunks.length > 0 && !chunksHasMore && <div className="chunk-load-end">已加载全部 Chunk</div>}
      {notice && <div className="notice management-notice"><CircleAlert size={16} />{notice}<button type="button" aria-label="关闭提示" onClick={() => setNotice('')}><X size={15} /></button></div>}
    </section>
  }

  const renderFiles = () => chunkFile ? renderChunks() : (
    <section className="file-management-page"><div className="page-hero file-page-hero"><div className="hero-copy"><span className="eyebrow">FILE MANAGER</span><h1>{activeWorkspaceName}</h1><p>{currentFolder === null ? '在根目录整理文件和一级文件夹。' : `正在查看“${currentFolderItem?.name || '文件夹'}”。`}</p></div><div className="file-actions">{currentFolder === null && <button className="management-button secondary" type="button" disabled={importBusy || batchAction !== null} onClick={openCreateFolderDialog}><FolderPlus size={16} />新建文件夹</button>}{currentFolder === null && <button className="management-button secondary" type="button" disabled={importBusy || batchAction !== null} onClick={() => void importDirectory()}><FolderUp size={16} />导入目录</button>}<FileUpload onFilesAdded={files => void uploadFiles(files)} accept=".pdf,application/pdf">
              <FileUploadTrigger asChild>
                <button className="management-button" type="button" disabled={batchAction !== null}>
                  <Upload size={16} />{currentFolder === null ? '上传到根目录' : '上传到当前文件夹'}
                </button>
              </FileUploadTrigger>
              <FileUploadContent className="file-upload-overlay">
                <div className="file-upload-overlay-card"><Upload size={28} /><strong>释放文件以上传</strong><span>仅支持 PDF 文件</span></div>
              </FileUploadContent>
            </FileUpload></div></div><div className="file-summary"><span><strong>{files.length}</strong> 文件</span><span><strong>{indexedFiles.length}</strong> 已索引</span><span><strong>{formatBytes(totalSize)}</strong> 占用空间</span><span className="file-progress"><span>索引就绪度</span><b>{indexPercent}%</b><i><em style={{ width: `${indexPercent}%` }} /></i></span></div><section className="file-browser"><div className="browser-toolbar"><div className="file-breadcrumb"><button type="button" className={currentFolder === null ? 'current drop-root' : 'drop-root'} onClick={() => setCurrentFolder(null)} onDragOver={handleRootDragOver} onDrop={handleRootDrop}>根目录</button>{currentFolder !== null && <><span>/</span><button type="button" className="current">{currentFolderItem?.name || '文件夹'}</button></>}</div><label className="file-search"><Search size={16} /><input value={fileQuery} onChange={event => setFileQuery(event.target.value)} type="search" placeholder="搜索文件名或类型…" /></label><select value={fileFilter} onChange={event => setFileFilter(event.target.value as FileFilter)} aria-label="筛选状态"><option value="all">全部状态</option><option value="completed">已索引</option><option value="parsing">解析中</option><option value="failed">失败</option></select><button className={`management-button secondary batch-mode-toggle ${batchMode ? 'active' : ''}`} type="button" disabled={batchAction !== null} onClick={toggleBatchMode}>{batchMode ? '退出批量操作' : '批量操作'}</button></div>{batchMode && selectedVisibleFileIds.length > 0 && <div className="file-batch-toolbar"><div className="file-selection-summary"><span className="file-selection-count">{selectedVisibleFileIds.length}</span><span>个文件已选中</span></div><div className="file-batch-actions">{currentFolder === null && <button className="management-button secondary" type="button" disabled={!folderItems.length || batchAction !== null} title={folderItems.length ? '选择目标文件夹' : '请先创建文件夹'} onClick={openBatchMoveDialog}><Folder size={15} />移动到文件夹</button>}<button className="management-button secondary" type="button" disabled={batchAction !== null} onClick={() => void reindexSelectedFiles()}><RefreshCw size={15} className={batchAction === 'reindex' ? 'spin' : ''} />批量重新解析</button><button className="management-button danger" type="button" disabled={batchAction !== null} onClick={() => void deleteSelectedFiles()}><Trash2 size={15} className={batchAction === 'delete' ? 'spin' : ''} />批量删除</button></div></div>}{currentFolder === null && folderItems.length > 0 && (
          <div className="folder-block">
            <div className="file-section-label"><span>文件夹</span><small>{folderItems.length} 个 · 可将文件拖到文件夹</small></div>
            <div className="folder-grid">
              {folderItems.map(folder => (
                <div key={folder.id} className={`folder-card ${dropFolderId === folder.id ? 'drop-target' : ''}`} onDragOver={event => handleFolderDragOver(event, folder.id)} onDragLeave={event => handleFolderDragLeave(event, folder.id)} onDrop={event => handleFolderDrop(event, folder.id)}>
                  <button className="folder-card-main" type="button" onClick={() => openWorkspaceFolder(folder)}>
                    <Folder size={21} />
                    <span><strong>{folder.name}</strong><small>{folder.file_count} 个文件 · {formatShortDate(folder.updated_at)}</small></span>
                  </button>
                  <div className="folder-card-tools">
                    <button type="button" title="重命名文件夹" aria-label={`重命名文件夹：${folder.name}`} onClick={() => openRenameFolderDialog(folder)}><Pencil size={14} /></button>
                    <button type="button" title="删除文件夹" aria-label={`删除文件夹：${folder.name}`} onClick={() => void deleteFolder(folder)}><Trash2 size={14} /></button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}{currentFolder === null && rootFiles.length > 0 && <div className="file-section-label root-label"><span>根目录文件</span><small>{rootFiles.length} 个</small></div>}{loading ? <div className="file-empty"><LoaderCircle size={18} className="spin" />正在加载文件…</div> : !filteredFiles.length && !(currentFolder === null && folderItems.length) ? <div className="file-empty"><span className="empty-icon"><Folder size={22} /></span><strong>{files.length ? '没有匹配的文件' : currentFolder !== null ? '这个文件夹还是空的' : '这个知识库还是空的'}</strong><span>{files.length ? '换个关键词或筛选条件试试。' : currentFolder !== null ? '上传第一份 PDF，开始构建这个文件夹。' : '上传第一份 PDF，开始构建这个知识库。'}</span></div> : filteredFiles.length > 0 ? <div className={`file-table ${batchMode ? 'batch-mode' : ''}`}><div className="file-table-head">{batchMode && <label className="file-select-cell" htmlFor="select-all-files"><input id="select-all-files" ref={selectAllFilesRef} className="file-select-checkbox" type="checkbox" checked={allVisibleFilesSelected} onChange={toggleAllVisibleFiles} disabled={!selectableFilteredFileIds.length || batchAction !== null} aria-label="选择当前列表中的全部文件" /><span className={`file-checkbox-visual ${allVisibleFilesSelected ? 'checked' : ''} ${someVisibleFilesSelected ? 'indeterminate' : ''}`} aria-hidden="true">{allVisibleFilesSelected && <Check size={12} />}</span></label>}<span className="file-drag-column" aria-hidden="true" />{renderFileSortHeader('名称', 'name')}{renderFileSortHeader('更新时间', 'updated_at')}{renderFileSortHeader('大小', 'size')}{renderFileSortHeader('状态', 'status')}<span /></div>{filteredFiles.map(file => { const deleting = deletingFileId === file.id; const localPending = file.id < 0; const selected = selectedFileIds.includes(file.id); return <div key={file.id} className={`file-row ${draggingFileId === file.id ? 'is-dragging' : ''} ${selected ? 'is-selected' : ''}`} draggable={movingFileId === null && batchAction === null && !deleting && !localPending} onDragStart={event => startDraggingFile(event, file)} onDragEnd={() => { setDraggingFileId(null); setDropFolderId(null) }}>{batchMode && <label className="file-select-cell" onClick={event => event.stopPropagation()}><input className="file-select-checkbox" type="checkbox" checked={selected} onChange={() => toggleFileSelection(file.id)} disabled={localPending || batchAction !== null} aria-label={`选择文件：${fileDisplayName(file)}`} /><span className={`file-checkbox-visual ${selected ? 'checked' : ''}`} aria-hidden="true">{selected && <Check size={12} />}</span></label>}<span className="drag-handle" title="拖动到文件夹"><GripVertical size={15} /></span><button className="file-name" type="button" disabled={deleting || localPending || batchAction !== null} onClick={() => openFile(file)}><span className="file-type"><FileText size={16} /></span><span><strong>{fileDisplayName(file)}</strong><small>{file.mime_type} · {file.source === 'directory' ? '本地导入' : '手动上传'}</small></span></button><span className="file-date">{formatDate(file.updated_at)}</span><span className="file-size">{formatBytes(file.size)}</span><span className={`file-status ${file.status}`}><i />{deleting ? deletionStatusMessage(file.status) : statusLabel(file.status)}</span><div className="file-row-actions">{deleting ? <button type="button" title={deletionStatusMessage(file.status)} disabled><LoaderCircle size={15} className="spin" /></button> : localPending ? <span className="file-row-pending" aria-hidden="true" /> : <><button type="button" title="重新建立索引" disabled={reindexingFileId === file.id || batchAction !== null || ['uploading', 'pending', 'parsing', 'vectorizing', 'processing'].includes(file.status)} onClick={() => void reindexFile(file)}><RefreshCw size={15} className={reindexingFileId === file.id || batchAction === 'reindex' ? 'spin' : ''} /></button><button className="file-open-button" type="button" title="打开文件" disabled={batchAction !== null} onClick={() => openFileContent(file)}>打开文件</button><button type="button" title="下载" disabled={batchAction !== null} onClick={() => { const link = document.createElement('a'); link.href = '/api/v1/files/' + file.id + '/content'; link.download = fileDisplayName(file); document.body.appendChild(link); link.click(); link.remove() }}><Download size={15} /></button><button type="button" title="删除" disabled={batchAction !== null} onClick={() => void deleteFile(file)}><Trash2 size={15} /></button></>}</div></div> })}</div> : null}</section>{notice && <div className="notice management-notice"><CircleAlert size={16} />{notice}<button type="button" aria-label="关闭提示" onClick={() => setNotice('')}><X size={15} /></button></div>}</section>
  )

  const renderFileDeleteDialog = () => fileDeleteTarget && (
    <div
      className="modal-backdrop file-delete-backdrop"
      role="presentation"
      onClick={event => {
        if (event.target === event.currentTarget && !fileDeleteBusy) setFileDeleteTarget(null)
      }}
    >
      <div className="create-dialog file-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="file-delete-title">
        <button className="modal-close" type="button" aria-label="关闭" disabled={fileDeleteBusy} onClick={() => setFileDeleteTarget(null)}><X size={18} /></button>
        <span className="eyebrow">DELETE FILE{fileDeleteTarget.files.length > 1 ? 'S' : ''}</span>
        <h2 id="file-delete-title">删除文件</h2>
        <p>{fileDeleteTarget.files.length === 1 ? `确定删除“${fileDisplayName(fileDeleteTarget.files[0])}”吗？此操作不可撤销。` : `确定删除选中的 ${fileDeleteTarget.files.length} 个文件吗？此操作不可撤销。`}</p>
        <div className="file-delete-list">
          {fileDeleteTarget.files.slice(0, 4).map(file => <div className="file-delete-item" key={file.id}><FileText size={16} /><span>{fileDisplayName(file)}</span></div>)}
          {fileDeleteTarget.files.length > 4 && <small>另有 {fileDeleteTarget.files.length - 4} 个文件</small>}
        </div>
        <div className="file-delete-warning"><CircleAlert size={16} /><span>删除后将同时清理文件内容、历史版本、Chunk 和索引。</span></div>
        <div className="dialog-actions">
          <button className="management-button secondary" type="button" disabled={fileDeleteBusy} onClick={() => setFileDeleteTarget(null)}>取消</button>
          <button className="management-button danger" type="button" disabled={fileDeleteBusy} onClick={() => void confirmFileDelete()}><Trash2 size={15} />{fileDeleteBusy ? '删除中…' : '删除文件'}</button>
        </div>
      </div>
    </div>
  )

  const renderFolderDeleteDialog = () => <>
    {workspaceDeleteTarget && <WorkspaceDeleteDialog key={workspaceDeleteTarget.id} workspace={workspaceDeleteTarget} fileCount={(filesByWorkspace[workspaceDeleteTarget.id] || []).length} busy={workspaceDeleteBusy} error={workspaceDeleteError} onClose={() => { if (!workspaceDeleteLock.current) setWorkspaceDeleteTarget(null) }} onConfirm={name => void confirmWorkspaceDelete(name)} />}
    {renderFileDeleteDialog()}
    {folderDeleteTarget && !folderDeleteVerificationOpen && (
    <div
      className="modal-backdrop folder-delete-backdrop"
      role="presentation"
      onClick={event => {
        if (event.target === event.currentTarget && folderDeleteAction === null) cancelFolderDelete()
      }}
    >
      <div className="create-dialog folder-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="folder-delete-title">
        <button className="modal-close" type="button" aria-label="关闭" disabled={folderDeleteAction !== null} onClick={cancelFolderDelete}><X size={18} /></button>
        <span className="eyebrow">DELETE FOLDER</span>
        <h2 id="folder-delete-title">删除文件夹</h2>
        <p>请选择删除方式。仅删除文件夹会把其中的文件移回知识库根目录。</p>
        <div className="folder-delete-summary"><Folder size={19} /><strong>{folderDeleteTarget.name}</strong><span>{folderDeleteTarget.file_count} 个文件</span></div>
        <div className="folder-delete-options">
          <button className="folder-delete-option" type="button" disabled={folderDeleteAction !== null} onClick={() => void confirmFolderDelete(false)}>
            <span><Folder size={17} /><strong>仅删除文件夹</strong><small>文件保留在知识库根目录</small></span><ChevronRight size={15} />
          </button>
          <button className="folder-delete-option danger" type="button" disabled={folderDeleteAction !== null} onClick={openFolderDeleteVerification}>
            <span><Trash2 size={17} /><strong>删除文件夹 + 文件</strong><small>同时删除其中的文件、Chunk 和索引</small></span><ChevronRight size={15} />
          </button>
        </div>
        <div className="dialog-actions">
          <button className="management-button secondary" type="button" disabled={folderDeleteAction !== null} onClick={cancelFolderDelete}>取消</button>
          {folderDeleteAction !== null && <span className="folder-delete-progress"><LoaderCircle size={14} className="spin" />正在删除…</span>}
        </div>
      </div>
    </div>
  )}
    {folderDeleteTarget && folderDeleteVerificationOpen && (
      <div
        className="modal-backdrop folder-delete-backdrop"
        role="presentation"
        onClick={event => {
          if (event.target === event.currentTarget && folderDeleteAction === null) cancelFolderDelete()
        }}
      >
        <div className="create-dialog folder-delete-dialog folder-delete-verify-dialog" role="dialog" aria-modal="true" aria-labelledby="folder-delete-verify-title">
          <button className="modal-close" type="button" aria-label="关闭" disabled={folderDeleteAction !== null} onClick={cancelFolderDelete}><X size={18} /></button>
          <span className="eyebrow">FINAL CONFIRMATION</span>
          <h2 id="folder-delete-verify-title">确认删除文件夹和文件</h2>
          <p>此操作不可撤销，将同时删除文件夹中的文件、Chunk、索引和存储内容。</p>
          <div className="folder-delete-summary"><Folder size={19} /><strong>{folderDeleteTarget.name}</strong><span>{folderDeleteTarget.file_count} 个文件</span></div>
          <label className="folder-delete-verification">请输入文件夹名称以确认<input value={folderDeleteVerification} onChange={event => setFolderDeleteVerification(event.target.value)} autoComplete="off" spellCheck={false} disabled={folderDeleteAction !== null} autoFocus placeholder={folderDeleteTarget.name} /></label>
          <div className="dialog-actions">
            <button className="management-button secondary" type="button" disabled={folderDeleteAction !== null} onClick={cancelFolderDelete}>取消</button>
            <button className="management-button danger" type="button" disabled={folderDeleteAction !== null || folderDeleteVerification.trim() !== folderDeleteTarget.name} onClick={() => void confirmFolderDelete(true)}><Trash2 size={15} />{folderDeleteAction !== null ? '删除中…' : '确认删除'}</button>
          </div>
        </div>
      </div>
    )}
  </>

  return <div className={`app-shell ${sidebarOpen ? '' : 'sidebar-collapsed'} ${sidebarResizing ? 'sidebar-resizing' : ''}`} style={{ gridTemplateColumns: sidebarOpen ? `${sidebarWidth}px minmax(0, 1fr)` : 'minmax(0, 1fr)' } as CSSProperties}>{sidebarOpen && renderSidebar()}{!sidebarOpen && <button className="sidebar-reveal-button" type="button" onClick={showSidebar} aria-label="显示侧边栏" title="显示侧边栏"><PanelLeftOpen size={17} /></button>}<main className="main-area">{renderHeader()}{view === 'chat' ? renderChat() : view === 'bases' ? renderBases() : view === 'settings' ? renderSettings() : renderFiles()}</main>{conversationDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget && conversationAction === null) setConversationDialogOpen(false) }}><form className="create-dialog conversation-dialog" onSubmit={submitConversationRename} role="dialog" aria-modal="true" aria-labelledby="conversation-dialog-title"><button className="modal-close" type="button" aria-label="关闭" disabled={conversationAction !== null} onClick={() => setConversationDialogOpen(false)}><X size={18} /></button><span className="eyebrow">RENAME CONVERSATION</span><h2 id="conversation-dialog-title">修改对话名称</h2><p>给这段对话设置一个更容易找到的名称。</p><label>对话名称<input value={conversationTitle} onChange={event => setConversationTitle(event.target.value)} autoFocus maxLength={300} placeholder="例如：年度报告分析" disabled={conversationAction !== null} /></label><div className="dialog-actions"><button className="management-button secondary" type="button" disabled={conversationAction !== null} onClick={() => setConversationDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={!conversationTitle.trim() || conversationAction !== null}>{conversationAction?.kind === 'rename' ? '保存中…' : '保存名称'}</button></div></form></div>}{createDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget) setCreateDialogOpen(false) }}><form className="create-dialog" onSubmit={submitWorkspace}><button className="modal-close" type="button" aria-label="关闭" onClick={() => setCreateDialogOpen(false)}><X size={18} /></button><span className="eyebrow">{workspaceDialogMode === 'rename' ? 'EDIT KNOWLEDGE BASE' : 'NEW KNOWLEDGE BASE'}</span><h2>{workspaceDialogMode === 'rename' ? '修改知识库' : '创建知识库'}</h2><p>{workspaceDialogMode === 'rename' ? '同时修改这个资料空间的名称和描述信息。' : '为新的资料空间起一个清晰的名字，并补充描述信息。'}</p><label>知识库名称<input value={newWorkspaceName} onChange={event => setNewWorkspaceName(event.target.value)} autoFocus placeholder="例如：行业研究资料" /></label><label>知识库描述（可选）<textarea value={newWorkspaceDescription} onChange={event => setNewWorkspaceDescription(event.target.value)} placeholder="例如：团队研发、产品和项目资料" rows={3} /></label><div className="dialog-actions"><button className="management-button secondary" type="button" onClick={() => setCreateDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={!newWorkspaceName.trim()}>{workspaceDialogMode === 'rename' ? '保存修改' : '创建知识库'}</button></div></form></div>}{folderDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget) setFolderDialogOpen(false) }}><form className="create-dialog" onSubmit={submitFolder}><button className="modal-close" type="button" aria-label="关闭" onClick={() => setFolderDialogOpen(false)}><X size={18} /></button><span className="eyebrow">{folderDialogMode === 'rename' ? 'RENAME FOLDER' : 'NEW FOLDER'}</span><h2>{folderDialogMode === 'rename' ? '重命名文件夹' : '新建文件夹'}</h2><p>{folderDialogMode === 'rename' ? '为这个文件夹换一个更清晰的名字。' : '文件夹位于知识库根目录，用于归档和管理文件。'}</p><label>文件夹名称<input value={newFolderName} onChange={event => setNewFolderName(event.target.value)} autoFocus placeholder="例如：年度报告" /></label><div className="dialog-actions"><button className="management-button secondary" type="button" onClick={() => setFolderDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={!newFolderName.trim()}>{folderDialogMode === 'rename' ? '保存名称' : '创建文件夹'}</button></div></form></div>}{batchMoveDialogOpen && <div className="modal-backdrop" onClick={event => { if (event.target === event.currentTarget) setBatchMoveDialogOpen(false) }}><form className="create-dialog batch-move-dialog" onSubmit={submitBatchMove}><button className="modal-close" type="button" aria-label="关闭" onClick={() => setBatchMoveDialogOpen(false)}><X size={18} /></button><span className="eyebrow">MOVE FILES</span><h2>移动到文件夹</h2><p>将已选中的 {selectedVisibleFileIds.length} 个根目录文件归档到一个一级文件夹。</p><label>目标文件夹<select value={batchMoveFolderId === null ? '' : String(batchMoveFolderId)} onChange={event => setBatchMoveFolderId(event.target.value ? Number(event.target.value) : null)} autoFocus><option value="">请选择文件夹</option>{folderItems.map(folder => <option key={folder.id} value={folder.id}>{folder.name} · {folder.file_count} 个文件</option>)}</select></label><div className="dialog-actions"><button className="management-button secondary" type="button" onClick={() => setBatchMoveDialogOpen(false)}>取消</button><button className="management-button" type="submit" disabled={batchMoveFolderId === null}>确认移动</button></div></form></div>}{renderFolderDeleteDialog()}</div>
}

export default App
