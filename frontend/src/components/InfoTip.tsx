import { ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Info } from 'lucide-react'

/** Small "i" button that explains the thing next to it. Click to open; click elsewhere, scroll or press Escape to close.
 *  Rendered in a portal so tables, sidebars and dialogs never clip it. */
export function InfoTip({ text, title, className = '', light = false }: { text?: ReactNode; title?: string; className?: string; light?: boolean }) {
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const id = useId()

  useLayoutEffect(() => {
    if (!open || !btn.current || !box.current) { setPos(null); return }
    const b = btn.current.getBoundingClientRect(), w = box.current.offsetWidth, h = box.current.offsetHeight
    const left = Math.max(8, Math.min(b.left + b.width / 2 - w / 2, window.innerWidth - w - 8))
    const below = b.bottom + 6
    const top = below + h > window.innerHeight - 8 ? Math.max(8, b.top - h - 6) : below
    setPos({ top, left })
  }, [open])

  useEffect(() => {
    if (!open) return
    const outside = (e: Event) => { const t = e.target as Node; if (!btn.current?.contains(t) && !box.current?.contains(t)) setOpen(false) }
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); setOpen(false) } }
    const resize = () => setOpen(false)
    document.addEventListener('pointerdown', outside, true); window.addEventListener('keydown', key, true)
    window.addEventListener('scroll', outside, true); window.addEventListener('resize', resize)
    return () => {
      document.removeEventListener('pointerdown', outside, true); window.removeEventListener('keydown', key, true)
      window.removeEventListener('scroll', outside, true); window.removeEventListener('resize', resize)
    }
  }, [open])

  if (!text) return null
  return (
    <>
      <button ref={btn} type="button" aria-label="More information" aria-expanded={open} aria-describedby={open ? id : undefined}
        className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full align-middle focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${light ? 'text-navy-300 hover:text-white' : 'text-slate-400 hover:text-brand-600'} ${className}`}
        onClick={e => { e.preventDefault(); e.stopPropagation(); setOpen(o => !o) }}>
        <Info className="h-3.5 w-3.5" />
      </button>
      {open && createPortal(
        <div ref={box} id={id} role="note" onClick={e => e.stopPropagation()}
          style={{ top: pos?.top ?? 0, left: pos?.left ?? 0, visibility: pos ? 'visible' : 'hidden' }}
          className="fixed z-[100] max-h-[70vh] w-72 max-w-[calc(100vw-16px)] cursor-auto overflow-y-auto whitespace-normal rounded-lg border border-slate-200 bg-white p-3 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-slate-700 shadow-xl">
          {title && <div className="mb-1 font-semibold text-navy-900">{title}</div>}
          {text}
        </div>, document.body)}
    </>
  )
}
