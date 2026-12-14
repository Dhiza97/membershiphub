import { useEffect, useId, useRef, useState } from 'react'
import { X } from 'lucide-react'

export function Drawer({ title, children, onClose, busy = false, wide = false }) {
  const dialogRef = useRef(null)
  const closeNotified = useRef(false)
  const [closing, setClosing] = useState(false)
  const titleId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    const previousFocus = document.activeElement
    dialog.showModal()
    return () => {
      dialog.close()
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus()
    }
  }, [])

  useEffect(() => {
    if (!closing) return undefined
    const timer = window.setTimeout(() => {
      if (!closeNotified.current) {
        closeNotified.current = true
        onClose()
      }
    }, 250)
    return () => window.clearTimeout(timer)
  }, [closing, onClose])

  function close() {
    if (!busy && !closing) setClosing(true)
  }

  return <dialog ref={dialogRef} aria-labelledby={titleId} onCancel={(event) => { event.preventDefault(); close() }} onKeyDown={(event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close() } }} onAnimationEnd={(event) => { if (event.target === event.currentTarget && event.animationName === 'drawer-exit' && !closeNotified.current) { closeNotified.current = true; onClose() } }} className={`${closing ? 'drawer-closing' : 'drawer-enter'} fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full ${wide ? 'max-w-4xl' : 'max-w-xl'} overflow-y-auto border-0 bg-white p-0 text-hub-ink shadow-2xl backdrop:bg-black/40`}>
    <div className="sticky top-0 z-10 flex min-h-16 items-center justify-between gap-4 border-b border-hub-line bg-white px-4 sm:px-6">
      <h2 id={titleId} className="min-w-0 wrap-break-word text-lg font-semibold">{title}</h2>
      <button type="button" onClick={close} disabled={busy || closing} aria-label="Close drawer" title="Close" className="grid size-10 shrink-0 place-items-center text-hub-muted hover:bg-[#f5f3f6] hover:text-hub-ink disabled:opacity-50"><X size={20} aria-hidden="true" /></button>
    </div>
    {typeof children === 'function' ? children(close) : children}
  </dialog>
}