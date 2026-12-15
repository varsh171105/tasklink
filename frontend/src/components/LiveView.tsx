import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

import type { Frame } from '@/hooks/useRun'
import type { RunStatus } from '@/lib/api'
import { cn } from '@/lib/utils'

type Driver = 'agent' | 'you' | 'none'

export function driverFor(status: RunStatus | null): Driver {
  if (status === 'waiting_for_user') return 'you'
  if (status === 'running' || status === 'queued') return 'agent'
  return 'none'
}

/** The signature element: a strip that shows who is driving the browser and slides when control passes. */
export function ControlStrip({ status }: { status: RunStatus | null }) {
  const driver = driverFor(status)
  const idle = driver === 'none'
  const doneLabel =
    status === 'succeeded' ? 'Finished' : status === 'failed' ? 'Stopped with a problem' : status === 'cancelled' ? 'Stopped' : null

  return (
    <div className="flex items-center gap-3 border-b-2 border-line bg-paper px-3 py-2.5">
      <div
        className="relative grid flex-1 grid-cols-2 rounded-full bg-fog p-1 text-sm font-bold"
        role="status"
        aria-live="polite"
        aria-label={driver === 'you' ? 'Your turn' : driver === 'agent' ? 'Agent is driving' : (doneLabel ?? 'Not started')}
      >
        <span
          aria-hidden
          className={cn(
            'absolute inset-y-1 left-1 w-[calc(50%-4px)] rounded-full transition-[transform,background-color,opacity] duration-500 ease-[cubic-bezier(.6,0,.2,1)]',
            driver === 'you' ? 'translate-x-full bg-you' : 'translate-x-0 bg-agent',
            idle && 'opacity-0',
          )}
        />
        <span
          className={cn(
            'relative z-10 flex items-center justify-center gap-2 py-1.5 transition-colors duration-300',
            driver === 'agent' ? 'text-white' : 'text-ink-soft',
          )}
        >
          <Pulse on={driver === 'agent'} tone="bg-white" />
          Agent is driving
        </span>
        <span
          className={cn(
            'relative z-10 flex items-center justify-center gap-2 py-1.5 transition-colors duration-300',
            driver === 'you' ? 'text-ink' : 'text-ink-soft',
          )}
        >
          <Pulse on={driver === 'you'} tone="bg-ink" />
          Your turn
        </span>
      </div>
      {doneLabel && <span className="hidden text-sm font-bold text-ink-soft sm:inline">{doneLabel}</span>}
    </div>
  )
}

function Pulse({ on, tone }: { on: boolean; tone: string }) {
  if (!on) return null
  return (
    <span className="relative flex size-2">
      <span className={cn('absolute inline-flex size-full animate-ping rounded-full opacity-60', tone)} />
      <span className={cn('relative inline-flex size-2 rounded-full', tone)} />
    </span>
  )
}

const MODIFIERS = (e: { altKey: boolean; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }) =>
  (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0) | (e.shiftKey ? 8 : 0)

const BUTTONS = ['left', 'middle', 'right'] as const

interface LiveViewProps {
  status: RunStatus | null
  frame: Frame | null
  send: (message: object) => void
  placeholder?: ReactNode
}

export function LiveView({ status, frame, send, placeholder }: LiveViewProps) {
  const driver = driverFor(status)
  const interactive = status === 'waiting_for_user' && frame !== null
  const surface = useRef<HTMLDivElement>(null)
  const typing = useRef<HTMLTextAreaElement>(null)
  const pendingMove = useRef<{ x: number; y: number } | null>(null)
  const width = frame?.width ?? 1280
  const height = frame?.height ?? 720

  // Map a pointer position on screen to page pixels in the remote browser.
  const toPage = (clientX: number, clientY: number) => {
    const rect = surface.current!.getBoundingClientRect()
    return {
      x: Math.round(((clientX - rect.left) / rect.width) * width),
      y: Math.round(((clientY - rect.top) / rect.height) * height),
    }
  }

  useEffect(() => {
    if (interactive) typing.current?.focus({ preventScroll: true })
  }, [interactive])

  useEffect(() => {
    const el = surface.current
    if (!el || !interactive) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const { x, y } = toPage(e.clientX, e.clientY)
      send({ type: 'wheel', x, y, dx: e.deltaX, dy: e.deltaY })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  })

  return (
    <section
      className={cn(
        'overflow-hidden rounded-2xl border-[3px] bg-paper transition-colors duration-500',
        driver === 'agent' && 'border-agent',
        driver === 'you' && 'border-you shadow-[0_0_0_6px_var(--color-you-tint)]',
        driver === 'none' && 'border-line',
      )}
      aria-label="Live browser"
    >
      <ControlStrip status={status} />
      <div className="relative bg-fog" style={{ aspectRatio: `${width} / ${height}` }}>
        {frame ? (
          <img
            src={`data:image/jpeg;base64,${frame.data}`}
            alt={`Live view of ${frame.url || 'the browser'}`}
            className="absolute inset-0 size-full select-none object-contain"
            draggable={false}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center p-6">{placeholder}</div>
        )}
        {interactive && (
          <div
            ref={surface}
            role="application"
            aria-label="Remote browser. Click and type here to use the page."
            className="absolute inset-0 cursor-pointer"
            onContextMenu={(e) => e.preventDefault()}
            onMouseDown={(e) => e.preventDefault()}
            onPointerDown={(e) => {
              typing.current?.focus({ preventScroll: true })
              const p = toPage(e.clientX, e.clientY)
              const button = BUTTONS[e.button] ?? 'left'
              send({ type: 'mouse', action: 'move', ...p })
              send({ type: 'mouse', action: 'down', ...p, button, clickCount: Math.max(1, e.detail) })
            }}
            onPointerUp={(e) => {
              const p = toPage(e.clientX, e.clientY)
              send({ type: 'mouse', action: 'up', ...p, button: BUTTONS[e.button] ?? 'left', clickCount: Math.max(1, e.detail) })
            }}
            onPointerMove={(e) => {
              const first = pendingMove.current === null
              pendingMove.current = toPage(e.clientX, e.clientY)
              if (first)
                requestAnimationFrame(() => {
                  if (pendingMove.current) send({ type: 'mouse', action: 'move', ...pendingMove.current })
                  pendingMove.current = null
                })
            }}
          >
            {/* Text arrives here from any keyboard: hardware, phone, IME, autofill or a password manager. */}
            <textarea
              ref={typing}
              aria-label="Type into the page"
              autoCapitalize="off"
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              className="pointer-events-none absolute top-0 left-0 size-px opacity-0"
              onInput={(e) => {
                const text = e.currentTarget.value
                e.currentTarget.value = ''
                if (text) send({ type: 'text', text })
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return
                const shortcut = e.metaKey || e.ctrlKey
                if (shortcut && e.key.toLowerCase() === 'v') return // paste arrives through onInput
                if (e.key.length === 1 && !shortcut) return // printable: arrives through onInput
                e.preventDefault()
                const text = e.key === 'Enter' ? '\r' : ''
                send({ type: 'key', action: 'down', key: e.key, code: e.code, keyCode: e.keyCode, modifiers: MODIFIERS(e), text })
              }}
              onKeyUp={(e) => {
                if (e.key.length === 1 && !(e.metaKey || e.ctrlKey)) return
                send({ type: 'key', action: 'up', key: e.key, code: e.code, keyCode: e.keyCode, modifiers: MODIFIERS(e) })
              }}
            />
          </div>
        )}
      </div>
      {frame?.url && (
        <div className="truncate border-t-2 border-line px-4 py-2 font-mono text-xs text-ink-soft">{frame.url}</div>
      )}
    </section>
  )
}
