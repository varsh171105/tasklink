import { ArrowUpRight } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { Logo } from '@/components/Header'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'

const SITES = [
  { name: 'Instagram', url: 'https://www.instagram.com/accounts/login/' },
  { name: 'LinkedIn', url: 'https://www.linkedin.com/login' },
  { name: 'Google', url: 'https://accounts.google.com/' },
  { name: 'Canva', url: 'https://www.canva.com/login' },
  { name: 'Facebook', url: 'https://www.facebook.com/login/' },
  { name: 'Amazon', url: 'https://www.amazon.com/' },
]

/** The page the sign-in window opens on. It runs inside TaskLink's own Chrome, not the person's browser. */
export function SignInPage() {
  const [closing, setClosing] = useState(false)

  const done = async () => {
    setClosing(true)
    try {
      await api.closeSignInWindow() // quits this window, which saves the sign-ins
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not close the window.')
      setClosing(false)
    }
  }

  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex w-full max-w-3xl items-center px-5 py-5 sm:px-8">
        <Logo />
      </header>
      <main className="mx-auto w-full max-w-3xl px-5 pb-20 sm:px-8">
        <p className="inline-flex rounded-full bg-you px-3 py-1 text-sm font-bold text-ink">Your turn</p>
        <h1 className="display mt-4 text-[40px] leading-[1.02] font-bold sm:text-[52px]">
          Sign in to the sites your tasks use.
        </h1>
        <p className="mt-4 max-w-xl text-lg text-ink-soft">
          This window is the browser TaskLink's agent uses. Whatever you sign in to here, runs can use later. Type
          your password yourself; TaskLink never sees it.
        </p>

        <ul className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {SITES.map((site) => (
            <li key={site.name}>
              <a
                href={site.url}
                target="_blank"
                rel="noreferrer"
                className="group flex items-center justify-between rounded-2xl border-2 border-line bg-paper px-4 py-4 font-bold transition-colors hover:border-agent hover:text-agent"
              >
                {site.name}
                <ArrowUpRight aria-hidden className="size-4 text-ink-soft transition-colors group-hover:text-agent" />
              </a>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-sm text-ink-soft">Each opens in a new tab. For any other site, type its address in the bar above.</p>

        <div className="mt-10 flex flex-col gap-4 rounded-3xl bg-ink p-5 text-white sm:flex-row sm:items-center sm:p-6">
          <p className="flex-1 text-[15px]">
            Finished? This closes the window and saves your sign-ins. Quitting Chrome with Cmd+Q does the same.
          </p>
          <Button variant="you" size="lg" disabled={closing} onClick={done}>
            {closing ? 'Saving…' : "I'm done signing in"}
          </Button>
        </div>
      </main>
    </div>
  )
}
