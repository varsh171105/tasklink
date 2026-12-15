import { KeyRound, Play, RotateCcw, Square } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { toast } from 'sonner'

import { Header, useHealth } from '@/components/Header'
import { LiveView } from '@/components/LiveView'
import { StepLog } from '@/components/StepLog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { isActive, useRun } from '@/hooks/useRun'
import { api, type Run, type Task } from '@/lib/api'

export function TaskPage() {
  const { slug = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const health = useHealth()
  const [task, setTask] = useState<Task | null>(null)
  const [missing, setMissing] = useState(false)
  const [starting, setStarting] = useState(false)

  const runId = params.get('run') ? Number(params.get('run')) : null
  const live = useRun(runId, slug)
  const active = isActive(live.status)

  useEffect(() => {
    api
      .getTask(slug)
      .then(setTask)
      .catch(() => setMissing(true))
  }, [slug, live.run?.id])

  const start = async () => {
    setStarting(true)
    try {
      const run = await api.startRun(slug)
      setParams({ run: String(run.id) })
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not start the run.')
    } finally {
      setStarting(false)
    }
  }

  const stop = async () => {
    if (runId === null) return
    try {
      await api.cancel(runId, slug)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not stop the run.')
    }
  }

  if (missing)
    return (
      <div className="min-h-dvh">
        <Header />
        <main className="mx-auto max-w-xl px-5 pt-16 text-center">
          <h1 className="display text-4xl font-bold">This link doesn't lead to a task</h1>
          <p className="mt-4 text-ink-soft">Check that the whole link was copied, or ask the person who sent it for a new one.</p>
          <Button asChild variant="ink" className="mt-8">
            <Link to="/">Make your own link</Link>
          </Button>
        </main>
      </div>
    )

  const canRun = health?.api_key_set !== false

  return (
    <div className="min-h-dvh">
      <Header health={health} />
      <main className="mx-auto w-full max-w-6xl px-5 pb-20 sm:px-8">
        <section className="pt-2 pb-6 sm:pt-6">
          <p className="text-sm font-bold text-ink-soft">Shared task</p>
          <h1 className="display mt-1 max-w-4xl text-[32px] leading-[1.05] font-bold sm:text-[46px]">
            {task?.title ?? ' '}
          </h1>
          {task && (
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[15px] text-ink-soft">
              {task.instructions !== task.title && <p className="w-full max-w-3xl">{task.instructions}</p>}
              {task.start_url && <span className="font-mono text-sm">{task.start_url}</span>}
              {task.has_replay && (
                <Badge variant="agent" title="This task worked before; the agent will follow the saved steps">
                  Saved recipe: faster run
                </Badge>
              )}
            </div>
          )}
        </section>

        <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div>
            <LiveView
              status={live.status}
              frame={live.frame}
              send={live.send}
              placeholder={
                runId === null ? (
                  <div className="max-w-md text-center">
                    <p className="text-[17px] text-ink-soft">
                      When you press Run, an agent opens a browser here and does this task while you watch. It
                      stops and hands over to you whenever a password, code or payment is needed.
                    </p>
                    <Button size="lg" className="mt-6" onClick={start} disabled={starting || !task || !canRun}>
                      <Play />
                      {starting ? 'Starting…' : 'Run this task'}
                    </Button>
                    {!canRun && <p className="mt-3 text-sm text-brick">This server has no API key yet, so tasks can't run.</p>}
                  </div>
                ) : (
                  <p className="text-ink-soft">{active || live.status === null ? 'Opening the browser…' : 'No picture from this run.'}</p>
                )
              }
            />
            {active && (
              <div className="mt-3 flex justify-end">
                <Button variant="danger" size="sm" onClick={stop}>
                  <Square /> Stop the agent
                </Button>
              </div>
            )}
          </div>

          <aside className="flex min-w-0 flex-col gap-4">
            {live.status === 'waiting_for_user' && runId !== null && (
              <HandoffCard runId={runId} slug={slug} reason={live.handoffReason} />
            )}
            {live.run && !active && <ResultCard run={live.run} onRunAgain={start} starting={starting} />}
            <div className="rounded-2xl border-2 border-line bg-paper p-5">
              <h2 className="mb-4 text-sm font-bold text-ink-soft">What's happening</h2>
              <div className="max-h-[420px] overflow-y-auto pr-1 lg:max-h-[520px]">
                <StepLog steps={live.steps} active={active && live.status !== 'waiting_for_user'} />
              </div>
            </div>
          </aside>
        </div>
      </main>
    </div>
  )
}

function HandoffCard({ runId, slug, reason }: { runId: number; slug: string; reason: string | null }) {
  const [note, setNote] = useState('')
  const [sending, setSending] = useState(false)

  const handBack = async () => {
    setSending(true)
    try {
      await api.resume(runId, slug, note)
      toast.success('Handed back to the agent')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not hand back.')
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="animate-rise rounded-2xl bg-you-tint p-5 ring-2 ring-you">
      <p className="flex items-center gap-2 text-sm font-bold text-you-ink">
        <KeyRound className="size-4" /> Your turn
      </p>
      <p className="mt-2 text-xl leading-snug font-bold">{reason ?? 'The agent needs you to do this part.'}</p>
      <p className="mt-3 text-[15px] text-ink-soft">
        Click inside the browser and type as usual. The agent is never given your passwords, and it waits until
        you hand back.
      </p>
      <label htmlFor="note" className="mt-4 block text-sm font-bold text-you-ink">
        Anything the agent should know? (optional)
      </label>
      <Input id="note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} className="mt-1.5 border-you/40" />
      <Button variant="ink" className="mt-4 w-full" onClick={handBack} disabled={sending}>
        {sending ? 'Handing back…' : 'Hand back to agent'}
      </Button>
    </div>
  )
}

function ResultCard({ run, onRunAgain, starting }: { run: Run; onRunAgain: () => void; starting: boolean }) {
  const ok = run.status === 'succeeded'
  const title = ok ? 'Done' : run.status === 'cancelled' ? 'Stopped' : "Didn't finish"
  return (
    <div className={`animate-rise rounded-2xl p-5 ${ok ? 'bg-fern-tint' : 'bg-paper ring-2 ring-line'}`}>
      <p className={`text-sm font-bold ${ok ? 'text-fern' : 'text-ink-soft'}`}>{title}</p>
      {run.result && <p className="mt-2 text-[17px] leading-snug">{run.result}</p>}
      {!ok && run.error && run.error !== run.result && <p className="mt-2 text-[15px] text-brick">{run.error}</p>}
      <p className="mt-3 text-sm text-ink-soft">
        {run.steps_taken} step{run.steps_taken === 1 ? '' : 's'}
        {run.mode === 'replay' && ' · from saved recipe'}
        {run.cost_usd != null && ` · $${run.cost_usd.toFixed(3)} of Claude usage`}
      </p>
      <Button variant="outline" size="sm" className="mt-4" onClick={onRunAgain} disabled={starting}>
        <RotateCcw /> Run again
      </Button>
    </div>
  )
}
