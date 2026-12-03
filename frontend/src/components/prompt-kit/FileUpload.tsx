"use client"

import { cn } from "@/lib/utils"
import { Children, cloneElement, createContext, createPortal, useCallback, useContext, useEffect, useRef, useState } from "react"

type FileUploadContextValue = {
  isDragging: boolean
  inputRef: React.RefObject<HTMLInputElement | null>
  multiple?: boolean
  disabled?: boolean
}

const INTERNAL_FILE_DRAG_TYPE = "application/x-knowledge-file"

function isExternalFileDrag(event: DragEvent) {
  const types = Array.from(event.dataTransfer?.types || [])
  return types.includes("Files") && !types.includes(INTERNAL_FILE_DRAG_TYPE)
}

const FileUploadContext = createContext<FileUploadContextValue | null>(null)

export type FileUploadProps = { onFilesAdded: (files: File[]) => void; children: React.ReactNode; multiple?: boolean; accept?: string; disabled?: boolean }

function FileUpload({ onFilesAdded, children, multiple = true, accept, disabled = false }: FileUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [isDragging, setIsDragging] = useState(false)
  const dragCounter = useRef(0)
  const handleFiles = useCallback((files: FileList) => onFilesAdded(multiple ? Array.from(files) : Array.from(files).slice(0, 1)), [multiple, onFilesAdded])

  useEffect(() => {
    const handleDrag = (event: DragEvent) => { event.preventDefault(); event.stopPropagation() }
    const handleDragIn = (event: DragEvent) => { if (!isExternalFileDrag(event)) return; handleDrag(event); dragCounter.current++; if (event.dataTransfer?.items.length) setIsDragging(true) }
    const handleDragOut = (event: DragEvent) => { if (!isExternalFileDrag(event)) return; handleDrag(event); dragCounter.current--; if (dragCounter.current === 0) setIsDragging(false) }
    const handleDrop = (event: DragEvent) => { if (!isExternalFileDrag(event)) return; handleDrag(event); setIsDragging(false); dragCounter.current = 0; if (event.dataTransfer?.files.length) handleFiles(event.dataTransfer.files) }
    window.addEventListener("dragenter", handleDragIn); window.addEventListener("dragleave", handleDragOut); window.addEventListener("dragover", handleDrag); window.addEventListener("drop", handleDrop)
    return () => { window.removeEventListener("dragenter", handleDragIn); window.removeEventListener("dragleave", handleDragOut); window.removeEventListener("dragover", handleDrag); window.removeEventListener("drop", handleDrop) }
  }, [handleFiles])

  const handleFileSelect = (event: React.ChangeEvent<HTMLInputElement>) => { if (event.target.files?.length) handleFiles(event.target.files); event.target.value = "" }

  return <FileUploadContext.Provider value={{ isDragging, inputRef, multiple, disabled }}><input type="file" ref={inputRef} onChange={handleFileSelect} className="hidden" multiple={multiple} accept={accept} aria-hidden disabled={disabled} />{children}</FileUploadContext.Provider>
}

export type FileUploadTriggerProps = React.ComponentPropsWithoutRef<"button"> & { asChild?: boolean }
function FileUploadTrigger({ asChild = false, className, children, ...props }: FileUploadTriggerProps) {
  const context = useContext(FileUploadContext)
  const handleClick = () => context?.inputRef.current?.click()
  if (asChild) {
    const child = Children.only(children) as React.ReactElement<React.HTMLAttributes<HTMLElement>>
    return cloneElement(child, { ...props, role: "button", className: cn(className, child.props.className), onClick: event => { event.stopPropagation(); handleClick(); child.props.onClick?.(event) } })
  }
  return <button type="button" className={className} onClick={handleClick} {...props}>{children}</button>
}

type FileUploadContentProps = React.HTMLAttributes<HTMLDivElement>
function FileUploadContent({ className, ...props }: FileUploadContentProps) {
  const context = useContext(FileUploadContext)
  const [mounted, setMounted] = useState(false)
  useEffect(() => { setMounted(true); return () => setMounted(false) }, [])
  if (!context?.isDragging || !mounted || context.disabled) return null
  return createPortal(<div className={cn("bg-background/80 fixed inset-0 z-50 flex items-center justify-center backdrop-blur-sm", className)} {...props} />, document.body)
}

export { FileUpload, FileUploadTrigger, FileUploadContent }
