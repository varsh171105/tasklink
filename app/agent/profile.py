"""TaskLink's saved Chrome profile: the person signs in to sites once, and every run reuses those sign-ins.

The sign-in window is plain Chrome on the profile: no DevTools port and no agent attached, so signing in
is the same as in any browser. Chrome lets one process use a profile at a time, so runs wait until the
window is closed.
"""

import asyncio
import contextlib
import os
import shutil
import signal
import subprocess
from pathlib import Path

from browser_use.browser.local import find_binary

from app.config import Settings


def lock_pid(profile_dir: Path) -> int | None:
    """The pid of the Chrome holding the profile, from its SingletonLock ("host-pid"), or None if free."""
    try:
        target = os.readlink(profile_dir / "SingletonLock")
    except OSError:
        return None
    pid_text = target.rsplit("-", 1)[-1]
    if not pid_text.isdigit():
        return None
    pid = int(pid_text)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None  # a lock left behind by a Chrome that crashed
    except PermissionError:
        pass
    return pid


def profile_in_use(profile_dir: Path) -> bool:
    return lock_pid(profile_dir) is not None


def clear_stale_lock(profile_dir: Path) -> None:
    """Chrome on macOS can leave its lock files behind on SIGTERM; drop them once the process is gone,
    so a later process that happens to reuse the pid can't make the profile look busy."""
    if lock_pid(profile_dir) is not None:
        return
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        with contextlib.suppress(FileNotFoundError):
            (profile_dir / name).unlink()


SIGN_IN_MARKER = ".tasklink-sign-in-used"


def has_saved_data(profile_dir: Path) -> bool:
    """True once the person has opened the sign-in window (runs alone also create the profile folder)."""
    return (profile_dir / SIGN_IN_MARKER).exists()


class SignInWindow:
    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None

    def is_open(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def open(self, settings: Settings, start_url: str) -> None:
        if self.is_open():
            return
        profile_dir = settings.chrome_profile_dir
        if profile_in_use(profile_dir):
            raise RuntimeError(
                "The TaskLink browser is busy with a run. Try again when the run has finished."
            )
        profile_dir.mkdir(parents=True, exist_ok=True)
        (profile_dir / SIGN_IN_MARKER).touch()
        args = [
            find_binary(chrome_only=True),
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-search-engine-choice-screen",
            "--new-window",
            start_url,
        ]
        self._proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def close(self, profile_dir: Path) -> None:
        """Quit the window the way Chrome expects (SIGTERM), so it saves cookies before exiting.

        After a server restart TaskLink no longer holds the process handle, so it uses the profile lock's pid.
        Callers make sure no run is using the profile first.
        """
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.to_thread(proc.wait, 15)
            except subprocess.TimeoutExpired:
                proc.kill()
                await asyncio.to_thread(proc.wait)
        elif (pid := lock_pid(profile_dir)) is not None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGTERM)
            for _ in range(150):  # up to 15 s
                if lock_pid(profile_dir) is None:
                    break
                await asyncio.sleep(0.1)
        clear_stale_lock(profile_dir)


sign_in_window = SignInWindow()


async def forget_all_sign_ins(settings: Settings) -> None:
    """Sign out of every site by deleting the saved profile."""
    await sign_in_window.close(settings.chrome_profile_dir)
    with contextlib.suppress(FileNotFoundError):
        await asyncio.to_thread(shutil.rmtree, settings.chrome_profile_dir)
