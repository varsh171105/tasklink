import { KeyRound } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { api, type Profile } from '@/lib/api'

export function useProfile() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const refresh = useCallback(() => {
    api.getProfile().then(setProfile).catch(() => setProfile(null))
  }, [])

  useEffect(() => {
    refresh()
    // The person signs in over in Chrome; catch up when they come back to this tab.
    window.addEventListener('focus', refresh)
    return () => window.removeEventListener('focus', refresh)
  }, [refresh])

  useEffect(() => {
    if (!profile?.window_open) return
    const timer = setInterval(refresh, 3000) // notices when the window is quit from Chrome itself
    return () => clearInterval(timer)
  }, [profile?.window_open, refresh])

  return { profile, setProfile, refresh }
}

export function SavedSignIns() {
  const { profile, setProfile } = useProfile()
  const [busy, setBusy] = useState(false)

  if (!profile?.enabled) return null

  const act = async (fn: () => Promise<Profile>, failure: string) => {
    setBusy(true)
    try {
      setProfile(await fn())
    } catch (err) {
      toast.error(err instanceof Error ? err.message : failure)
    } finally {
      setBusy(false)
    }
  }

  const open = profile.window_open
  return (
    <section
      aria-labelledby="sign-ins-title"
      className={`mt-10 flex flex-col gap-5 rounded-3xl border-2 p-5 transition-colors sm:flex-row sm:items-center sm:p-7 ${
        open ? 'border-you bg-you-tint' : 'border-line bg-paper'
      }`}
    >
      <span
        aria-hidden
        className={`flex size-12 shrink-0 items-center justify-center rounded-2xl ${open ? 'bg-you text-ink' : 'bg-fog text-ink-soft'}`}
      >
        <KeyRound className="size-5" />
      </span>
      <div className="min-w-0 flex-1" aria-live="polite">
        <h2 id="sign-ins-title" className="display text-xl font-bold">
          {open ? 'Sign in, then come back here' : 'Saved sign-ins'}
        </h2>
        <p className="mt-1 max-w-2xl text-[15px] text-ink-soft">
          {open
            ? "A Chrome window is open on this Mac. Sign in to the sites your tasks need, the same way you always do. Puzzles there are a one-time thing."
            : profile.has_saved_data
              ? 'Runs start signed in to every site you signed into. Sign-ins stay until the site logs you out or you forget them here.'
              : 'Sign in to sites like Instagram or LinkedIn once, in a Chrome window TaskLink keeps. Every run after that starts already signed in.'}
        </p>
        {!open && profile.has_saved_data && (
          <p className="mt-2 text-sm text-ink-soft">
            Anyone who opens your links runs them as you, so only share links with people you trust.
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2 sm:justify-end">
        {open ? (
          <Button variant="you" disabled={busy} onClick={() => act(api.closeSignInWindow, 'Could not close the window.')}>
            I'm done signing in
          </Button>
        ) : (
          <>
            <Button variant="ink" disabled={busy} onClick={() => act(api.openSignInWindow, 'Could not open the window.')}>
              {profile.has_saved_data ? 'Sign in to more sites' : 'Open sign-in window'}
            </Button>
            {profile.has_saved_data && (
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => {
                  if (window.confirm('Sign TaskLink out of every site? You would need to sign in again before tasks that need an account.'))
                    act(api.forgetSignIns, 'Could not forget the sign-ins.')
                }}
              >
                Forget all sign-ins
              </Button>
            )}
          </>
        )}
      </div>
    </section>
  )
}
