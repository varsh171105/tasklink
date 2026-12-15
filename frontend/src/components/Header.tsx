import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { api, type Health } from '@/lib/api'

export function Logo() {
  return (
    <Link to="/" className="flex items-center gap-2.5 rounded-lg">
      <span aria-hidden className="relative flex h-5 w-10 overflow-hidden rounded-full bg-agent">
        <span className="absolute inset-y-0 right-0 w-5 rounded-full bg-you" />
      </span>
      <span className="display text-[22px] font-bold">TaskLink</span>
    </Link>
  )
}

export function useHealth() {
  const [health, setHealth] = useState<Health | null>(null)
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null))
  }, [])
  return health
}

export function Header({ health }: { health?: Health | null }) {
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
      <Logo />
      {health?.owner && (
        <div className="flex items-center gap-2">
          {health.api_key_set ? (
            <Badge variant="neutral" title="The model and browser this server uses">
              <span className="font-mono font-medium">{health.model.replace('claude-', '')}</span>
              <span aria-hidden>·</span>
              {health.browser === 'chrome-profile' ? 'saved Chrome' : health.browser}
            </Badge>
          ) : (
            <Badge variant="brick">API key missing</Badge>
          )}
        </div>
      )}
    </header>
  )
}
