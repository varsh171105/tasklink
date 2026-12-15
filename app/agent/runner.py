"""Runs a task with Browser Use + Claude and streams everything to the people watching it."""

import asyncio
import contextlib
import contextvars
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Keep Browser Use quiet and local: no anonymous telemetry, no update checks, no cloud login prompts.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")
os.environ.setdefault("BROWSER_USE_NO_UPDATE_CHECK", "true")
os.environ.setdefault("BROWSER_USE_AUTO_LOGIN", "false")

from browser_use import Agent, Browser, ChatAnthropic, Tools  # noqa: E402
from sqlmodel import Session  # noqa: E402

from app.agent.cdp import LiveView  # noqa: E402
from app.agent.chrome import launch_chrome  # noqa: E402
from app.config import ROOT_DIR, get_settings  # noqa: E402
from app.db import Run, Step, Task, get_engine, utcnow  # noqa: E402

log = logging.getLogger("tasklink.runner")

MAX_CONCURRENT_RUNS = 2
HANDOFF_TIMEOUT_S = 15 * 60
RUN_TIMEOUT_S = 30 * 60
MAX_REPLAY_CHARS = 12_000

SYSTEM_MESSAGE = """\
You are TaskLink's agent. You are completing a task for a non-technical person who is watching \
your browser live, so act clearly and calmly.

- Begin EVERY python cell with one comment line in plain, friendly English that says what you are \
about to do, for example `# Opening LinkedIn settings`. No code words in that line.
- You are never given passwords, one-time/verification codes, card numbers or other secrets. Never \
guess or type them. When the task needs the person to sign in, enter a code, pay, solve a CAPTCHA, \
or make a personal choice, call the `request_human_help` tool with one short instruction for them \
(for example "Please sign in to LinkedIn, then press Hand back to agent"). It returns once they are done; then \
look at the page again and carry on.
- The browser may already be signed in to the site from an earlier visit. Open the page first and only \
ask for a sign-in if the site actually shows a sign-in form or says you are signed out.
- Before anything irreversible (a payment, a purchase, deleting data, sending a message, posting \
publicly) call `request_human_help` so the person can check it and do that final click themselves.
- Stay in one tab where you can.
- When you finish, reply with a short plain-English summary of what you did, written to the person.
"""


def frame_path(run_id: int):
    return ROOT_DIR / "data" / "frames" / f"{run_id}.json"


current_run: contextvars.ContextVar["RunSession | None"] = contextvars.ContextVar("current_run", default=None)


@dataclass
class RunSession:
    run_id: int
    task_id: int
    loop: asyncio.AbstractEventLoop
    status: str = "queued"
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    history: list[dict] = field(default_factory=list)
    last_frame: dict | None = None
    handoff_reason: str | None = None
    resume_event: asyncio.Event = field(default_factory=asyncio.Event)
    resume_note: str = ""
    live: LiveView | None = None
    task: asyncio.Task | None = None
    step_index: int = 0
    sensitive_warned: set[str] = field(default_factory=set)

    # ---- streaming ----

    def publish(self, event: dict) -> None:
        if event["type"] == "frame":
            self.last_frame = event
        else:
            self.history.append(event)
        for q in list(self.subscribers):
            if q.full():
                if event["type"] == "frame":
                    continue  # drop frames for slow viewers, never steps
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(event)

    def publish_threadsafe(self, event: dict) -> None:
        self.loop.call_soon_threadsafe(self.publish, event)

    def snapshot(self) -> list[dict]:
        events = [{"type": "status", "status": self.status, "handoff_reason": self.handoff_reason}]
        if self.last_frame:  # before the history: the history may end with "end", after which nothing is sent
            events.append(self.last_frame)
        events += [e for e in self.history if e["type"] != "status"]
        return events

    def save_last_frame(self) -> None:
        """Keep the final screen so a finished run still shows where it ended."""
        if self.last_frame:
            path = frame_path(self.run_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.last_frame))

    # ---- state ----

    def set_status(self, status: str, **fields: Any) -> None:
        self.status = status
        with Session(get_engine()) as db:
            run = db.get(Run, self.run_id)
            if run:
                run.status = status
                for k, v in fields.items():
                    setattr(run, k, v)
                db.add(run)
                db.commit()
        # Everything published goes out as JSON: send dates as ISO text.
        safe = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in fields.items()}
        self.publish({"type": "status", "status": status, "handoff_reason": self.handoff_reason, **safe})

    def add_step(self, text: str, kind: str = "action") -> None:
        self.step_index += 1
        url = self.live.current_url if self.live else None
        with Session(get_engine()) as db:
            db.add(Step(run_id=self.run_id, index=self.step_index, kind=kind, text=text, url=url))
            run = db.get(Run, self.run_id)
            if run and kind == "action":
                run.steps_taken += 1
                db.add(run)
            db.commit()
        self.publish({"type": "step", "index": self.step_index, "kind": kind, "text": text, "url": url})

    async def check_sensitive(self) -> None:
        if not self.live or self.status != "running":
            return
        kinds = await self.live.sensitive_fields()
        new = [k for k in kinds if k not in self.sensitive_warned]
        if new:
            self.sensitive_warned.update(new)
            label = {"password": "a password", "otp": "a verification code", "payment": "payment details"}
            names = " and ".join(label[k] for k in new)
            self.add_step(f"This page asks for {names}. The agent will hand this part to you.", kind="info")

    # ---- hand-off ----

    async def wait_for_person(self, reason: str) -> str:
        self.handoff_reason = reason
        self.resume_event.clear()
        self.resume_note = ""
        self.add_step(reason, kind="handoff")
        self.set_status("waiting_for_user")
        try:
            await asyncio.wait_for(self.resume_event.wait(), HANDOFF_TIMEOUT_S)
        except TimeoutError:
            self.handoff_reason = None
            self.set_status("running")
            return (
                "The person did not respond within 15 minutes. Stop and explain what is left for them to do."
            )
        self.handoff_reason = None
        self.add_step("You handed control back. The agent is continuing.", kind="info")
        self.set_status("running")
        note = f" Their note: {self.resume_note}" if self.resume_note else ""
        return f"The person handed control back.{note} Look at the page again before your next action."

    def resume(self, note: str = "") -> bool:
        if self.status != "waiting_for_user":
            return False
        self.resume_note = note.strip()[:500]
        self.resume_event.set()
        return True


class _StepLogHandler(logging.Handler):
    """Browser Use logs one line per step ("step 3: <first line of the cell>"). Route it to its run."""

    STEP = re.compile(r"^step (\d+): (.*?)(?: -> (.*))?$", re.S)

    def emit(self, record: logging.LogRecord) -> None:
        session = current_run.get()
        if session is None:
            return
        match = self.STEP.match(record.getMessage())
        if not match:
            return
        line, error = match.group(2).strip(), match.group(3)
        text = line.lstrip("#").strip() if line.startswith("#") else f"Working: {line[:80]}"
        session.loop.call_soon_threadsafe(session.add_step, text)
        if error:
            session.loop.call_soon_threadsafe(
                session.add_step, f"Hit a snag, retrying ({error[:120]})", "error"
            )
        session.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(session.check_sensitive()))


def _build_prompt(task: Task) -> str:
    parts = [f"Task: {task.instructions.strip()}"]
    if task.start_url:
        parts.append(f"Start at: {task.start_url}")
    if task.replay_actions:
        cells = "\n\n".join(f"# --- cell {i + 1} ---\n{c}" for i, c in enumerate(task.replay_actions))
        parts.append(
            "A previous run completed this exact task successfully with the Python cells below. They are "
            "likely to work again: reuse them (combining steps where you safely can) instead of exploring "
            "from scratch, and adapt only if the page has changed.\n\n" + cells
        )
    return "\n\n".join(parts)


def _extract_cells(result: Any) -> list[str]:
    """The Python cells the agent ran, for the replay cache."""
    cells: list[str] = []
    for message in getattr(result, "messages", None) or []:
        for part in getattr(message, "parts", []):
            if getattr(part, "part_kind", "") != "tool-call" or getattr(part, "tool_name", "") != "python":
                continue
            args = part.args
            if isinstance(args, str):
                with contextlib.suppress(json.JSONDecodeError):
                    args = json.loads(args)
            code = args.get("code") if isinstance(args, dict) else None
            if code:
                cells.append(code)
    total, kept = 0, []
    for code in cells:
        total += len(code)
        if total > MAX_REPLAY_CHARS:
            break
        kept.append(code)
    return kept


class RunManager:
    def __init__(self) -> None:
        self.sessions: dict[int, RunSession] = {}
        # A saved profile can be open in one Chrome at a time, so runs on it take turns.
        self._profile_slot = asyncio.Semaphore(1)
        self._fresh_slots = asyncio.Semaphore(MAX_CONCURRENT_RUNS)
        handler = _StepLogHandler(level=logging.INFO)
        bu_logger = logging.getLogger("browser_use")
        bu_logger.addHandler(handler)
        if bu_logger.level == logging.NOTSET or bu_logger.level > logging.INFO:
            bu_logger.setLevel(logging.INFO)

    def get(self, run_id: int) -> RunSession | None:
        return self.sessions.get(run_id)

    def start(self, task: Task, run: Run, fresh_browser: bool = False) -> RunSession:
        """fresh_browser: never use the owner's saved sign-ins (runs started from someone else's device)."""
        session = RunSession(run_id=run.id, task_id=task.id, loop=asyncio.get_running_loop())
        self.sessions[run.id] = session
        session.task = asyncio.create_task(self._run(session, task.id, fresh_browser))
        return session

    def cancel(self, run_id: int) -> bool:
        session = self.sessions.get(run_id)
        if not session or not session.task or session.task.done():
            return False
        session.task.cancel()
        return True

    async def _run(self, session: RunSession, task_id: int, fresh_browser: bool = False) -> None:
        current_run.set(session)
        settings = get_settings()
        if fresh_browser and settings.browser == "chrome-profile":
            settings = settings.model_copy(update={"browser": "chromium"})
        slots = self._profile_slot if settings.browser == "chrome-profile" else self._fresh_slots
        chrome = None
        agent = None
        try:
            async with slots:
                with Session(get_engine()) as db:
                    task = db.get(Task, task_id)
                    db.expunge(task)
                if not settings.anthropic_api_key:
                    raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to the .env file and restart.")

                session.set_status(
                    "running", model=settings.model, mode="replay" if task.replay_actions else "agent"
                )
                session.add_step("Starting a browser", kind="info")
                chrome = await launch_chrome(settings)

                async def on_frame(data: str, meta: dict) -> None:
                    session.publish({"type": "frame", "data": data, **meta})

                session.live = LiveView(await asyncio.to_thread(chrome.browser_ws_url), on_frame)
                await session.live.start()
                if task.replay_actions:
                    session.add_step("Found a saved recipe for this task. Replaying it.", kind="info")

                tools = Tools()

                @tools.action(
                    "Pause and hand the browser to the person watching. Use it for sign-in, passwords, "
                    "verification codes, payments, CAPTCHAs, personal choices and final confirmation of "
                    "anything irreversible. `instruction` is one short sentence telling them what to do."
                )
                async def request_human_help(instruction: str) -> str:
                    return await session.wait_for_person(instruction)

                agent = Agent(
                    _build_prompt(task),
                    llm=ChatAnthropic(settings.model, api_key=settings.anthropic_api_key),
                    browser=Browser(cdp_url=chrome.http_url),
                    tools=tools,
                    extend_system_message=SYSTEM_MESSAGE,
                    judge=False,  # the judge is one more model call per run; skip it to save credits
                    workspace=ROOT_DIR / "data" / "workspaces" / str(session.run_id),
                )
                result = await agent.run(max_steps=settings.max_steps, timeout=RUN_TIMEOUT_S)

                ok = result.status == "completed" and result.success is not False
                summary = result.text or (result.error or "The agent stopped without a summary.")
                fields = {
                    "result": summary,
                    "error": None if ok else (result.error or f"Run ended: {result.status}"),
                    "cost_usd": result.cost_usd,
                    "finished_at": utcnow(),
                }
                session.add_step(summary, kind="done" if ok else "error")
                if ok:
                    cells = _extract_cells(result)
                    if cells:
                        with Session(get_engine()) as db:
                            t = db.get(Task, task_id)
                            t.replay_actions, t.replay_run_id = cells, session.run_id
                            db.add(t)
                            db.commit()
                session.set_status("succeeded" if ok else "failed", **fields)
        except asyncio.CancelledError:
            session.add_step("Run cancelled.", kind="error")
            session.set_status("cancelled", finished_at=utcnow())
        except Exception as e:
            log.exception("run %s failed", session.run_id)
            session.add_step(f"Something went wrong: {e}", kind="error")
            session.set_status("failed", error=str(e)[:1000], finished_at=utcnow())
        finally:
            if agent is not None:
                with contextlib.suppress(Exception):
                    await agent.close()
            if session.live:
                with contextlib.suppress(Exception):
                    await session.live.close()
            if chrome is not None:
                await chrome.close()
            with contextlib.suppress(OSError):
                session.save_last_frame()
            session.publish({"type": "end"})


manager: RunManager | None = None


def get_manager() -> RunManager:
    global manager
    if manager is None:
        manager = RunManager()
    return manager
