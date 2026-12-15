"""Launch a local Chrome with a DevTools port that both Browser Use and TaskLink connect to.

TaskLink owns the Chrome process so it can open its own CDP connection next to the agent's:
that connection streams the screencast and forwards the user's clicks and keys during a hand-off.
"""

import asyncio
import contextlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from browser_use.browser.local import find_binary

from app.agent.profile import clear_stale_lock, profile_in_use
from app.config import Settings

VIEWPORT = (1280, 800)


@dataclass
class LaunchedChrome:
    proc: subprocess.Popen
    port: int
    user_data_dir: Path
    temp_profile: bool
    _closed: bool = field(default=False, repr=False)

    @property
    def http_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def browser_ws_url(self) -> str:
        with urllib.request.urlopen(f"{self.http_url}/json/version", timeout=3) as r:
            return json.loads(r.read())["webSocketDebuggerUrl"]

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.proc.poll() is None:
            self.proc.terminate()  # SIGTERM lets Chrome write cookies to a saved profile before exiting
            try:
                await asyncio.to_thread(self.proc.wait, 5 if self.temp_profile else 15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.temp_profile:
            await asyncio.to_thread(shutil.rmtree, self.user_data_dir, True)
        else:
            clear_stale_lock(self.user_data_dir)


async def launch_chrome(settings: Settings) -> LaunchedChrome:
    chrome_only = settings.browser in ("chrome", "chrome-profile")
    binary = find_binary(chrome_only=chrome_only)

    if settings.browser == "chrome-profile":
        user_data_dir = settings.chrome_profile_dir
        if profile_in_use(user_data_dir):
            raise RuntimeError(
                'The TaskLink browser is open for signing in. Click "I\'m done signing in" on the '
                "TaskLink home page, then run the task again."
            )
        user_data_dir.mkdir(parents=True, exist_ok=True)
        temp_profile = False
    else:
        user_data_dir = Path(tempfile.mkdtemp(prefix="tasklink-chrome-"))
        temp_profile = True

    port_file = user_data_dir / "DevToolsActivePort"
    with contextlib.suppress(FileNotFoundError):
        port_file.unlink()

    args = [
        binary,
        "--remote-debugging-port=0",  # Chrome picks a free port and writes it to DevToolsActivePort
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={user_data_dir}",
        f"--window-size={VIEWPORT[0]},{VIEWPORT[1]}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,OptimizationHints,MediaRouter",
        "--disable-search-engine-choice-screen",
        "--password-store=basic",
    ]
    if settings.headless:
        args.append("--headless=new")
    else:
        # A visible window may sit behind others; keep it painting so the live view keeps streaming.
        args += ["--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]
    if settings.chrome_no_sandbox:
        args += ["--no-sandbox", "--disable-dev-shm-usage"]
    args.append("about:blank")

    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for _ in range(150):  # up to 15 s
        if proc.poll() is not None:
            raise RuntimeError(
                f"Chrome exited during start (code {proc.returncode}). If TASKLINK_BROWSER=chrome-profile, "
                "close the TaskLink sign-in window and retry."
            )
        if port_file.exists():
            text = port_file.read_text().split()
            if text:
                chrome = LaunchedChrome(proc, int(text[0]), user_data_dir, temp_profile)
                try:
                    await asyncio.to_thread(chrome.browser_ws_url)
                    return chrome
                except OSError:
                    pass
        await asyncio.sleep(0.1)

    proc.kill()
    raise RuntimeError("Chrome did not open its DevTools port within 15 seconds")
