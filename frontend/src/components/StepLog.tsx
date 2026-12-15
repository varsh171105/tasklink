import { useEffect, useRef } from 'react'

import type { Step } from '@/lib/api'
import { cn } from '@/lib/utils'

// The dot says who acted: cobalt for the agent, marigold for the person, green/red for the outcome.
const DOT: Record<Step['kind'], string> = {
  action: 'bg-agent',
  info: 'bg-ink-soft/40',
  handoff: 'bg-you',
  done: 'bg-fern',
  error: 'bg-brick',
}

export function StepLog({ steps, active }: { steps: Step[]; active: boolean }) {
  const end = useRef<HTMLLIElement>(null)

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [steps.length])

  if (steps.length === 0) {
    return <p className="px-1 text-[15px] text-ink-soft">Each step the agent takes will appear here.</p>
  }

  return (
    <ol className="relative space-y-0" aria-live="polite" aria-label="What the agent has done">
      {steps.map((step, i) => (
        <li key={step.index} className="relative flex gap-3 pb-4 animate-rise">
          {i < steps.length - 1 && <span aria-hidden className="absolute top-4 left-[5px] h-full w-0.5 bg-line" />}
          <span aria-hidden className={cn('relative mt-[7px] size-3 shrink-0 rounded-full ring-4 ring-paper', DOT[step.kind])} />
          <p
            className={cn(
              'min-w-0 text-[15px] leading-snug',
              step.kind === 'info' && 'text-ink-soft',
              step.kind === 'handoff' && 'font-bold text-you-ink',
              step.kind === 'error' && 'text-brick',
              step.kind === 'done' && 'font-bold text-fern',
            )}
          >
            {step.text}
          </p>
        </li>
      ))}
      {active && (
        <li ref={end} className="flex items-center gap-3 pl-0.5 text-sm text-ink-soft">
          <span aria-hidden className="size-2 animate-pulse rounded-full bg-agent" />
          Working…
        </li>
      )}
      {!active && <li ref={end} aria-hidden />}
    </ol>
  )
}
