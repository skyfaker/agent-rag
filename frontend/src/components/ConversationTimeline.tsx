import { useEffect, useMemo, useRef, useState } from 'react'
import { useStickToBottomContext } from 'use-stick-to-bottom'

type TimelineMessage = { id: number; role: 'user' | 'assistant'; content: string }

export function ConversationTimeline({ messages }: { messages: TimelineMessage[] }) {
  const { scrollRef, contentRef, stopScroll } = useStickToBottomContext()
  const [activeId, setActiveId] = useState<number | null>(null)
  const [preview, setPreview] = useState<{ id: number; top: number } | null>(null)
  const railRef = useRef<HTMLElement>(null)
  const turns = useMemo(() => messages.flatMap((message, index) => message.role === 'user'
    ? [{ ...message, answer: messages[index + 1]?.role === 'assistant' ? messages[index + 1].content : '' }]
    : []), [messages])

  useEffect(() => {
    const scroll = scrollRef.current
    const content = contentRef.current
    if (!scroll || !content || !turns.length) return
    let frame = 0
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const top = scroll.getBoundingClientRect().top + 80
        let current = turns[0].id
        for (const turn of turns) {
          const element = content.querySelector<HTMLElement>(`#message-${turn.id}`)
          if (element && element.getBoundingClientRect().top <= top) current = turn.id
        }
        if (scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 8) current = turns[turns.length - 1].id
        setActiveId(current)
      })
    }
    let hideScrollbarTimer: number | undefined
    const revealScrollbar = () => {
      scroll.classList.add('is-scrolling')
      window.clearTimeout(hideScrollbarTimer)
      hideScrollbarTimer = window.setTimeout(() => scroll.classList.remove('is-scrolling'), 700)
    }
    const handleScroll = () => {
      revealScrollbar()
      update()
    }
    scroll.addEventListener('scroll', handleScroll, { passive: true })
    const observer = new ResizeObserver(update)
    observer.observe(content)
    observer.observe(scroll)
    update()
    return () => {
      scroll.removeEventListener('scroll', handleScroll)
      window.clearTimeout(hideScrollbarTimer)
      scroll.classList.remove('is-scrolling')
      observer.disconnect()
      cancelAnimationFrame(frame)
    }
  }, [turns, scrollRef, contentRef])

  useEffect(() => {
    const mark = railRef.current?.querySelector<HTMLElement>('.timeline-mark.is-active')
    const list = mark?.parentElement
    if (!mark || !list) return
    const offset = mark.getBoundingClientRect().top - list.getBoundingClientRect().top
    if (offset < 0 || offset + mark.offsetHeight > list.clientHeight) {
      list.scrollTop += offset - list.clientHeight / 2 + mark.offsetHeight / 2
    }
  }, [activeId])

  const jump = (id: number) => {
    const scroll = scrollRef.current
    const target = contentRef.current?.querySelector<HTMLElement>(`#message-${id}`)
    if (!scroll || !target) return
    stopScroll()
    scroll.scrollTo({ top: scroll.scrollTop + target.getBoundingClientRect().top - scroll.getBoundingClientRect().top - 28, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
    setActiveId(id)
  }
  const showPreview = (id: number, element: HTMLElement) => {
    const rail = railRef.current?.getBoundingClientRect()
    if (rail) setPreview({ id, top: Math.max(0, Math.min(element.getBoundingClientRect().top - rail.top - 30, rail.height - 150)) })
  }
  if (!turns.length) return null
  const selected = turns.find(turn => turn.id === preview?.id)
  return <nav ref={railRef} className="conversation-timeline" aria-label="历史消息导航" onMouseLeave={() => setPreview(null)}>
    <span className="timeline-caption" aria-hidden="true">{turns.length.toString().padStart(2, '0')}</span>
    <div className="timeline-marks" onScroll={() => setPreview(null)}>
      {turns.map((turn, index) => <button key={turn.id} type="button" className={`timeline-mark ${activeId === turn.id ? 'is-active' : ''}`} aria-label={`跳转到第 ${index + 1} 轮：${turn.content.slice(0, 80)}`} aria-current={activeId === turn.id ? 'step' : undefined} aria-controls={`message-${turn.id}`}
        onClick={() => jump(turn.id)} onMouseEnter={event => showPreview(turn.id, event.currentTarget)} onFocus={event => showPreview(turn.id, event.currentTarget)} onBlur={() => setPreview(null)}
        onKeyDown={event => {
          if (event.key === 'Escape') setPreview(null)
          const next = event.key === 'ArrowDown' ? index + 1 : event.key === 'ArrowUp' ? index - 1 : event.key === 'Home' ? 0 : event.key === 'End' ? turns.length - 1 : null
          if (next === null) return
          event.preventDefault()
          railRef.current?.querySelectorAll<HTMLButtonElement>('.timeline-mark')[Math.max(0, Math.min(next, turns.length - 1))]?.focus()
        }}><span /></button>)}
    </div>
    {selected && preview && <div className="timeline-preview" style={{ top: preview.top }} role="tooltip"><small>第 {turns.indexOf(selected) + 1} / {turns.length} 轮对话</small><strong>{selected.content}</strong><p>{selected.answer || '回答生成中…'}</p><span>点击刻度，跳转到这轮对话</span></div>}
  </nav>
}
