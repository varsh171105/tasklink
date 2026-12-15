import { useCallback, useEffect, useRef, useState } from 'react'

import { api, type Run, type RunStatus, type Step } from '@/lib/api'

export interface Frame {
  data: string
  width: number
  height: number
  url: string
}

export interface RunState {
  status: RunStatus | null
  steps: Step[]
  frame: Frame | null
  handoffReason: string | null
  run: Run | null
  connected: boolean
}

const ACTIVE: RunStatus[] = ['queued', 'running', 'waiting_for_user']

export const isActive = (status: RunStatus | null) => status !== null && ACTIVE.includes(status)

/** Follows one run: live over the WebSocket while it is active, from the API once it has finished. */
export function useRun(runId: number | null, slug: string) {
  const [state, setState] = useState<RunState>(empty())
  const socket = useRef<WebSocket | null>(null)

  useEffect(() => {
    setState(empty())
    if (runId === null) return
    let closed = false // this effect was cleaned up
    let ended = false // the server said the run is over
    let retry: ReturnType<typeof setTimeout> | undefined

    const loadFinished = async () => {
      const [run, steps, frame] = await Promise.all([
        api.getRun(runId, slug),
        api.getSteps(runId, slug),
        api.getFrame(runId, slug).catch(() => null),
      ])
      if (!closed)
        setState((s) => ({ ...s, run, steps, status: run.status, handoffReason: null, frame: s.frame ?? frame }))
    }

    const onEvent = (event: Record<string, any>) => {
      switch (event.type) {
        case 'frame':
          setState((s) => ({
            ...s,
            frame: { data: event.data, width: event.width, height: event.height, url: event.url },
          }))
          break
        case 'step':
          setState((s) =>
            s.steps.some((x) => x.index === event.index)
              ? s
              : { ...s, steps: [...s.steps, { index: event.index, kind: event.kind, text: event.text, url: event.url }] },
          )
          break
        case 'status':
          setState((s) => ({ ...s, status: event.status, handoffReason: event.handoff_reason ?? null }))
          break
        case 'end':
        case 'gone':
          ended = true
          void loadFinished()
          break
      }
    }

    const connect = () => {
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${window.location.host}/ws/runs/${runId}?slug=${slug}`)
      socket.current = ws
      ws.onopen = () => setState((s) => ({ ...s, connected: true }))
      ws.onmessage = (msg) => onEvent(JSON.parse(msg.data))
      // A dropped connection mid-run: reconnect, and the server replays the run so far.
      ws.onclose = () => {
        setState((s) => ({ ...s, connected: false }))
        if (closed || ended) return
        retry = setTimeout(async () => {
          try {
            const run = await api.getRun(runId, slug)
            if (isActive(run.status)) connect()
            else void loadFinished()
          } catch {
            connect()
          }
        }, 1000)
      }
    }

    connect()

    return () => {
      closed = true
      clearTimeout(retry)
      socket.current?.close()
      socket.current = null
    }
  }, [runId, slug])

  const send = useCallback((message: object) => {
    const ws = socket.current
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message))
  }, [])

  return { ...state, send }
}

function empty(): RunState {
  return { status: null, steps: [], frame: null, handoffReason: null, run: null, connected: false }
}
