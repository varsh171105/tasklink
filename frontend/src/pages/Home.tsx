import { ArrowRight, Check, Copy, ExternalLink, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { Header, useHealth } from '@/components/Header'
import { SavedSignIns } from '@/components/SavedSignIns'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { api, shareUrl, type RunStatus, type Task } from '@/lib/api'

const EXAMPLES = [
  'Open Wikipedia, search for "Python (programming language)" and tell me who created it',
  'Go to linkedin.com, open Settings, Display, and turn on dark mode',
  'On canva.com, start a new Instagram post design',
]

export function Home() {
  const health = useHealth()
  const [instructions, setInstructions] = useState('')
  const [startUrl, setStartUrl] = useState('')
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState<Task | null>(null)
  const [tasks, setTasks] = useState<Task[] | null>(null)
  const [query, setQuery] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    api.listTasks().then(setTasks).catch(() => setTasks([]))
  }, [])

  const create = async (e: React.FormEvent) => {
    e.preventDefault()
    const text = instructions.trim()
    if (text.length < 5) {
      setProblem(
        text.length === 0
          ? 'The task box is empty. Type what should happen, or click one of the examples below.'
          : 'Add a few more words so the agent knows what to do.',
      )
      box.current?.focus()
      return
    }
    setProblem(null)
    setCreating(true)
    try {
      const task = await api.createTask({ instructions, start_url: startUrl || undefined })
      setCreated(task)
      setTasks((t) => [task, ...(t ?? [])])
      setInstructions('')
      setStartUrl('')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not create the link.')
    } finally {
      setCreating(false)
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!tasks || !q) return tasks
    return tasks.filter((t) => `${t.title} ${t.instructions} ${t.start_url ?? ''}`.toLowerCase().includes(q))
  }, [tasks, query])

  if (health && !health.owner) return <PrivateHome />

  const publicBase = health?.public_url || undefined

  return (
    <div className="min-h-dvh">
      <Header health={health} />
      <main className="mx-auto w-full max-w-6xl px-5 pb-24 sm:px-8">
        <section className="pt-6 pb-10 sm:pt-12">
          <h1 className="display max-w-3xl text-[44px] leading-[0.98] font-bold sm:text-[68px]">
            Send a link that <span className="text-agent">does it</span> for <span className="relative whitespace-nowrap">them<span aria-hidden className="absolute -bottom-1 left-0 h-2 w-full rounded-full bg-you" /></span>.
          </h1>
          <p className="mt-6 max-w-xl text-lg text-ink-soft">
            Write the task the way you'd explain it on a call. Whoever opens the link watches an agent do it in a
            live browser, and takes over for passwords, codes and payments.
          </p>
        </section>

        {health && !health.api_key_set && (
          <div className="mb-6 rounded-2xl border-2 border-brick/30 bg-brick-tint px-5 py-4 text-[15px] text-brick">
            <strong>Add your Anthropic API key to run tasks.</strong> Put it in the <code className="font-mono">.env</code>{' '}
            file as <code className="font-mono">ANTHROPIC_API_KEY</code>, then restart the server. You can create
            links now.
          </div>
        )}

        <form
          onSubmit={create}
          className={`rounded-3xl border-2 bg-paper p-5 shadow-[0_1px_0_var(--color-line)] transition-colors sm:p-7 ${problem ? 'border-brick/60' : 'border-line'}`}
        >
          <label htmlFor="instructions" className="text-sm font-bold text-ink-soft">
            What should happen?
          </label>
          <Textarea
            id="instructions"
            ref={box}
            value={instructions}
            onChange={(e) => {
              setInstructions(e.target.value)
              if (problem) setProblem(null)
            }}
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? 'instructions-problem' : undefined}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) create(e)
            }}
            rows={3}
            maxLength={4000}
            placeholder="Type the task here, the way you'd explain it on the phone…"
            className="mt-2 text-[22px] leading-snug placeholder:text-ink-soft/40 sm:text-[26px]"
          />
          {problem && (
            <p id="instructions-problem" role="alert" className="mt-1 text-[15px] font-bold text-brick">
              {problem}
            </p>
          )}
          <p className="mt-4 text-sm text-ink-soft">Or start from an example:</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => {
                  setInstructions(ex)
                  setProblem(null)
                }}
                className="cursor-pointer rounded-full bg-fog px-3 py-1 text-left text-sm text-ink-soft transition-colors hover:bg-agent-tint hover:text-agent-deep"
              >
                {ex.length > 52 ? `${ex.slice(0, 50)}…` : ex}
              </button>
            ))}
          </div>
          <div className="mt-6 flex flex-col gap-3 border-t-2 border-line pt-5 sm:flex-row sm:items-center">
            <label htmlFor="start-url" className="sr-only">
              Starting page (optional)
            </label>
            <Input
              id="start-url"
              value={startUrl}
              onChange={(e) => setStartUrl(e.target.value)}
              placeholder="Starting page (optional), e.g. linkedin.com"
              className="font-mono text-sm sm:max-w-sm"
            />
            <Button type="submit" size="lg" disabled={creating} className="sm:ml-auto">
              {creating ? 'Creating…' : 'Create link'}
              <ArrowRight />
            </Button>
          </div>
        </form>

        {created && <LinkSlip task={created} publicBase={publicBase} />}

        <SavedSignIns />

        <section className="mt-16">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <h2 className="display text-3xl font-bold">Your links</h2>
            <div className="relative sm:w-72">
              <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-ink-soft" />
              <label htmlFor="search" className="sr-only">
                Search your links
              </label>
              <Input
                id="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search your links"
                className="pl-10"
              />
            </div>
          </div>
          <TaskList tasks={filtered} hasQuery={query.trim().length > 0} publicBase={publicBase} />
        </section>
      </main>
    </div>
  )
}

function useCopy() {
  const [copied, setCopied] = useState<string | null>(null)
  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text)
    setCopied(text)
    toast.success('Link copied')
    setTimeout(() => setCopied((c) => (c === text ? null : c)), 1800)
  }
  return { copied, copy }
}

/** What someone sees at the root address of the tunnel: the list of links stays on the owner's Mac. */
function PrivateHome() {
  return (
    <div className="min-h-dvh">
      <Header />
      <main className="mx-auto w-full max-w-xl px-5 pt-16 pb-24 sm:px-8">
        <h1 className="display text-4xl leading-tight font-bold">Open the link you were sent.</h1>
        <p className="mt-4 text-lg text-ink-soft">
          TaskLink links look like <span className="font-mono text-base">…/t/abc123</span>. Each one opens a single
          task you can run and watch.
        </p>
      </main>
    </div>
  )
}

function LinkSlip({ task, publicBase }: { task: Task; publicBase?: string }) {
  const url = shareUrl(task.slug, publicBase)
  const { copied, copy } = useCopy()
  return (
    <div className="mt-5 flex animate-rise flex-col gap-4 rounded-3xl bg-ink p-5 text-white sm:flex-row sm:items-center sm:p-6">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold text-you">Your link is ready. Send it to whoever needs it done.</p>
        <p className="mt-1 truncate font-mono text-lg">{url}</p>
        {!publicBase && (
          <p className="mt-1 text-sm text-white/70">This address only works on this Mac until the public tunnel is on.</p>
        )}
      </div>
      <div className="flex gap-2">
        <Button variant="you" onClick={() => copy(url)}>
          {copied === url ? <Check /> : <Copy />}
          {copied === url ? 'Copied' : 'Copy link'}
        </Button>
        <Button asChild variant="outline" className="border-white/20 bg-transparent text-white hover:border-white/60">
          <Link to={`/t/${task.slug}`}>
            Open <ExternalLink />
          </Link>
        </Button>
      </div>
    </div>
  )
}

const STATUS_BADGE: Record<RunStatus, { label: string; variant: 'agent' | 'you' | 'fern' | 'brick' | 'neutral' }> = {
  queued: { label: 'Starting', variant: 'agent' },
  running: { label: 'Running', variant: 'agent' },
  waiting_for_user: { label: 'Waiting for them', variant: 'you' },
  succeeded: { label: 'Done', variant: 'fern' },
  failed: { label: 'Failed', variant: 'brick' },
  cancelled: { label: 'Stopped', variant: 'neutral' },
}

function TaskList({ tasks, hasQuery, publicBase }: { tasks: Task[] | null; hasQuery: boolean; publicBase?: string }) {
  const { copied, copy } = useCopy()
  if (tasks === null) return <p className="mt-6 text-ink-soft">Loading your links…</p>
  if (tasks.length === 0)
    return (
      <p className="mt-6 rounded-2xl border-2 border-dashed border-line px-5 py-8 text-center text-ink-soft">
        {hasQuery ? 'No links match that search.' : 'No links yet. Describe a task above to make your first one.'}
      </p>
    )
  return (
    <ul className="mt-6 divide-y-2 divide-line overflow-hidden rounded-2xl border-2 border-line bg-paper">
      {tasks.map((t) => {
        const url = shareUrl(t.slug, publicBase)
        const status = t.last_status ? STATUS_BADGE[t.last_status] : null
        return (
          <li key={t.slug} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1">
              <Link to={`/t/${t.slug}`} className="block truncate font-bold hover:text-agent">
                {t.title}
              </Link>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-ink-soft">
                <span className="font-mono text-xs">/t/{t.slug}</span>
                <span aria-hidden>·</span>
                <span>{t.run_count === 0 ? 'Not run yet' : `${t.run_count} run${t.run_count > 1 ? 's' : ''}`}</span>
                {status && <Badge variant={status.variant}>{status.label}</Badge>}
                {t.has_replay && (
                  <Badge variant="agent" title="A successful run was saved, so the next run replays it">
                    Saved recipe
                  </Badge>
                )}
              </div>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={() => copy(url)} aria-label={`Copy link for ${t.title}`}>
                {copied === url ? <Check /> : <Copy />}
                {copied === url ? 'Copied' : 'Copy'}
              </Button>
              <Button asChild variant="ghost" size="sm">
                <Link to={`/t/${t.slug}`}>Open</Link>
              </Button>
            </div>
          </li>
        )
      })}
    </ul>
  )
}
