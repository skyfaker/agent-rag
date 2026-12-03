import { useEffect, useRef, useState } from 'react'
import { CircleAlert, Database, LoaderCircle, Trash2, X } from 'lucide-react'

type Props = {
  workspace: { id: number; name: string }
  fileCount: number
  busy: boolean
  error: string
  onClose: () => void
  onConfirm: (name: string) => void
}

export function WorkspaceDeleteDialog({ workspace, fileCount, busy, error, onClose, onConfirm }: Props) {
  const [name, setName] = useState('')
  const dialogRef = useRef<HTMLFormElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const busyRef = useRef(busy)
  busyRef.current = busy

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null
    inputRef.current?.focus()
    return () => { previousFocus?.focus() }
  }, [])

  return <div className="modal-backdrop folder-delete-backdrop" onClick={event => {
    if (event.target === event.currentTarget && !busyRef.current) onClose()
  }}>
    <form ref={dialogRef} className="create-dialog workspace-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="workspace-delete-title" aria-describedby="workspace-delete-description" aria-busy={busy}
      onSubmit={event => { event.preventDefault(); if (!busy && name === workspace.name) onConfirm(name) }}
      onKeyDown={event => {
        if (event.key === 'Escape') { event.preventDefault(); if (!busyRef.current) onClose() }
        if (event.key !== 'Tab') return
        const elements = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)')
        if (!elements?.length) { event.preventDefault(); return }
        const first = elements[0], last = elements[elements.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }}>
      <button className="modal-close" type="button" aria-label="关闭" disabled={busy} onClick={onClose}><X size={18} /></button>
      <span className="delete-dialog-icon"><Trash2 size={23} /></span>
      <h2 id="workspace-delete-title">删除知识库</h2>
      <p id="workspace-delete-description">此操作不可撤销。请确认你不再需要这个知识库及其中的资料。</p>
      <div className="folder-delete-summary"><Database size={19} /><strong>{workspace.name}</strong><span>{fileCount} 个文件</span></div>
      <div className="file-delete-warning"><CircleAlert size={18} /><span>将永久删除所有文件夹、文件内容、历史版本、Chunk 和检索索引。已有对话历史会保留。</span></div>
      <label className="folder-delete-verification">请输入知识库名称 <strong>{workspace.name}</strong> 以确认
        <input ref={inputRef} value={name} onChange={event => setName(event.target.value)} autoComplete="off" spellCheck={false} readOnly={busy} placeholder="输入完整的知识库名称" aria-describedby="workspace-delete-hint" />
      </label>
      <small id="workspace-delete-hint" className="delete-name-hint">名称需完全一致，包括大小写和空格。</small>
      {error && <p className="delete-dialog-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button className="management-button secondary" type="button" disabled={busy} onClick={onClose}>取消</button>
        <button className="management-button danger" type="submit" disabled={busy || name !== workspace.name}>{busy ? <LoaderCircle size={15} className="spin" /> : <Trash2 size={15} />}{busy ? '正在删除文件和索引…' : '永久删除知识库'}</button>
      </div>
    </form>
  </div>
}
