"""TaskLink API: create shareable tasks, run them, and stream runs live over WebSockets."""

import asyncio
import contextlib
import json
import time
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, col, select
from starlette.requests import HTTPConnection

from app.agent.profile import forget_all_sign_ins, has_saved_data, profile_in_use, sign_in_window
from app.agent.runner import frame_path, get_manager
from app.config import ROOT_DIR, get_settings
from app.db import Run, Step, Task, get_engine, get_session, init_db, utcnow

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


def _setup_logfire(app: FastAPI) -> None:
    token = get_settings().logfire_token
    if not token:
        return
    import logfire

    logfire.configure(token=token, service_name="tasklink")
    logfire.instrument_fastapi(app)
    logfire.instrument_pydantic_ai()  # Browser Use 1.0 runs on Pydantic AI: traces every Claude call and its tokens


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Runs that were in flight when the server stopped can't continue.
    with Session(get_engine()) as db:
        for run in db.exec(select(Run).where(col(Run.status).in_(["queued", "running", "waiting_for_user"]))):
            run.status, run.error, run.finished_at = "failed", "Server restarted during the run", utcnow()
            db.add(run)
        db.commit()
    get_manager()
    yield
    manager = get_manager()
    for run_id in list(manager.sessions):
        manager.cancel(run_id)


app = FastAPI(title="TaskLink", lifespan=lifespan)
_setup_logfire(app)


# ---------- schemas ----------


class TaskCreate(BaseModel):
    instructions: str = Field(min_length=5, max_length=4000)
    title: str | None = Field(default=None, max_length=120)
    start_url: str | None = Field(default=None, max_length=2000)

    @field_validator("start_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if not v or not v.strip():
            return None
        v = v.strip()
        if not v.startswith(("http://", "https://")):
            v = "https://" + v
        return v


class TaskOut(BaseModel):
    slug: str
    title: str
    instructions: str
    start_url: str | None
    created_at: datetime
    share_url: str
    has_replay: bool
    run_count: int = 0
    last_status: str | None = None


class RunOut(BaseModel):
    id: int
    task_slug: str
    status: str
    mode: str
    model: str | None
    result: str | None
    error: str | None
    steps_taken: int
    cost_usd: float | None
    created_at: datetime
    finished_at: datetime | None


class StepOut(BaseModel):
    index: int
    kind: str
    text: str
    url: str | None


class ResumeIn(BaseModel):
    note: str = Field(default="", max_length=500)


def _auto_title(instructions: str, limit: int = 100) -> str:
    first_line = instructions.strip().split("\n")[0].strip()
    if len(first_line) <= limit:
        return first_line
    return first_line[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def _task_out(task: Task, db: Session) -> TaskOut:
    runs = db.exec(select(Run).where(Run.task_id == task.id).order_by(col(Run.id).desc())).all()
    return TaskOut(
        slug=task.slug,
        title=task.title,
        instructions=task.instructions,
        start_url=task.start_url,
        created_at=task.created_at,
        share_url=f"{get_settings().base_url.rstrip('/')}/t/{task.slug}",
        has_replay=bool(task.replay_actions),
        run_count=len(runs),
        last_status=runs[0].status if runs else None,
    )


def _run_out(run: Run, slug: str) -> RunOut:
    return RunOut(task_slug=slug, **run.model_dump(exclude={"task_id"}))


def _get_task(slug: str, db: Session) -> Task:
    task = db.exec(select(Task).where(Task.slug == slug)).first()
    if not task:
        raise HTTPException(404, "Task not found")
    return task


def _get_run(run_id: int, db: Session) -> tuple[Run, Task]:
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run, db.get(Task, run.task_id)


# ---------- who is asking: the owner on this computer, or someone with a link ----------

_LOOPBACK = {"127.0.0.1", "::1"}
_PROXY_HEADERS = ("cf-connecting-ip", "x-forwarded-for", "forwarded")


def is_owner(conn: HTTPConnection) -> bool:
    """The owner uses TaskLink on this computer, on the owner's port. Tunnels forward to the public port, so
    everything arriving there is someone with a link. Forwarding headers and other machines count as
    someone with a link too, in case a tunnel is ever pointed at the wrong port."""
    server = conn.scope.get("server") or ("", None)
    if server[1] == get_settings().public_port:
        return False
    host = conn.client.host if conn.client else ""
    return host in _LOOPBACK and not any(h in conn.headers for h in _PROXY_HEADERS)


def require_owner(request: Request) -> None:
    if not is_owner(request):
        raise HTTPException(403, "Only the owner can do this, on the computer TaskLink runs on.")


def _check_run_access(conn: HTTPConnection, run_id: int, slug: str | None) -> None:
    """Run ids are sequential, so people with a link only reach runs of the task that link is for."""
    if is_owner(conn):
        return
    with Session(get_engine()) as db:
        run = db.get(Run, run_id)
        task = db.get(Task, run.task_id) if run else None
    if not task or not slug or task.slug != slug:
        raise HTTPException(404, "Run not found")


_tunnel_cache: tuple[float, str] = (0.0, "")


def _fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=0.5) as r:
        return json.loads(r.read())


def _find_tunnel_url() -> str:
    s = get_settings()
    # ngrok (scripts/share.sh): only a tunnel that forwards to the public port counts.
    with contextlib.suppress(OSError, ValueError):
        for t in _fetch_json(f"http://{s.ngrok_api}/api/tunnels").get("tunnels", []):
            addr = str(t.get("config", {}).get("addr", ""))
            if t.get("public_url", "").startswith("https://") and addr.endswith(f":{s.public_port}"):
                return t["public_url"]
    # A cloudflared quick tunnel.
    with contextlib.suppress(OSError, ValueError):
        if hostname := _fetch_json(f"http://{s.tunnel_metrics}/quicktunnel").get("hostname", ""):
            return f"https://{hostname}"
    return ""


def public_url() -> str:
    """The address clients use: TASKLINK_PUBLIC_URL, else the address of a running tunnel."""
    global _tunnel_cache
    s = get_settings()
    if s.public_url:
        return s.public_url.rstrip("/")
    checked_at, url = _tunnel_cache
    if time.monotonic() - checked_at > 10:
        url = _find_tunnel_url().rstrip("/")
        _tunnel_cache = (time.monotonic(), url)
    return url


# ---------- API ----------


@app.get("/api/health")
def health(request: Request):
    s = get_settings()
    owner = is_owner(request)
    return {
        "ok": True,
        "model": s.model,
        "browser": s.browser,
        "api_key_set": bool(s.anthropic_api_key),
        "owner": owner,
        "public_url": public_url() if owner else "",
    }


@app.post("/api/tasks", response_model=TaskOut, status_code=201, dependencies=[Depends(require_owner)])
def create_task(body: TaskCreate, db: Session = Depends(get_session)):
    title = (body.title or "").strip() or _auto_title(body.instructions)
    task = Task(title=title, instructions=body.instructions.strip(), start_url=body.start_url)
    db.add(task)
    db.commit()
    db.refresh(task)
    return _task_out(task, db)


@app.get("/api/tasks", response_model=list[TaskOut], dependencies=[Depends(require_owner)])
def list_tasks(db: Session = Depends(get_session)):
    tasks = db.exec(select(Task).order_by(col(Task.id).desc()).limit(100)).all()
    return [_task_out(t, db) for t in tasks]


@app.get("/api/tasks/{slug}", response_model=TaskOut)
def get_task(slug: str, db: Session = Depends(get_session)):
    return _task_out(_get_task(slug, db), db)


@app.delete("/api/tasks/{slug}/replay", response_model=TaskOut, dependencies=[Depends(require_owner)])
def clear_replay(slug: str, db: Session = Depends(get_session)):
    task = _get_task(slug, db)
    task.replay_actions, task.replay_run_id = None, None
    db.add(task)
    db.commit()
    return _task_out(task, db)


@app.post("/api/tasks/{slug}/runs", response_model=RunOut, status_code=201)
async def start_run(slug: str, request: Request, db: Session = Depends(get_session)):
    if not get_settings().anthropic_api_key:
        raise HTTPException(400, "The server has no ANTHROPIC_API_KEY yet. Add it to .env and restart.")
    task = _get_task(slug, db)
    # People opening a shared link never get the owner's saved sign-ins.
    fresh_browser = not is_owner(request)
    if get_settings().browser == "chrome-profile" and not fresh_browser and _sign_in_window_open():
        raise HTTPException(
            409,
            'The TaskLink browser is open for signing in. Click "I\'m done signing in" on the home page first.',
        )
    run = Run(task_id=task.id)
    db.add(run)
    db.commit()
    db.refresh(run)
    get_manager().start(task, run, fresh_browser=fresh_browser)
    return _run_out(run, slug)


# ---------- saved browser profile (sign in once) ----------


class ProfileOut(BaseModel):
    enabled: bool
    window_open: bool
    has_saved_data: bool


def _profile_busy() -> bool:
    return any(s.status in ("queued", "running", "waiting_for_user") for s in get_manager().sessions.values())


def _sign_in_window_open() -> bool:
    # The profile is held either by the sign-in window or by a run's Chrome; with no run active, it's the window
    # (also after a server restart, when TaskLink no longer has the window's process handle).
    return sign_in_window.is_open() or (
        profile_in_use(get_settings().chrome_profile_dir) and not _profile_busy()
    )


def _profile_out() -> ProfileOut:
    s = get_settings()
    return ProfileOut(
        enabled=s.browser == "chrome-profile",
        window_open=_sign_in_window_open(),
        has_saved_data=has_saved_data(s.chrome_profile_dir),
    )


def _require_profile_mode() -> None:
    if get_settings().browser != "chrome-profile":
        raise HTTPException(
            400, "Set TASKLINK_BROWSER=chrome-profile in .env and restart to use a saved browser."
        )


@app.get("/api/profile", response_model=ProfileOut, dependencies=[Depends(require_owner)])
def get_profile():
    return _profile_out()


@app.post("/api/profile/open", response_model=ProfileOut, dependencies=[Depends(require_owner)])
def open_profile(request: Request):
    _require_profile_mode()
    if _profile_busy():
        raise HTTPException(
            409, "A task is running in the TaskLink browser. Open the sign-in window when it finishes."
        )
    try:
        sign_in_window.open(get_settings(), str(request.base_url).rstrip("/") + "/signin")
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return _profile_out()


@app.post("/api/profile/close", response_model=ProfileOut, dependencies=[Depends(require_owner)])
async def close_profile():
    if not _profile_busy():  # never stop a run's browser from here
        await sign_in_window.close(get_settings().chrome_profile_dir)
    return _profile_out()


@app.delete("/api/profile", response_model=ProfileOut, dependencies=[Depends(require_owner)])
async def reset_profile():
    _require_profile_mode()
    if _profile_busy():
        raise HTTPException(409, "A task is running in the TaskLink browser. Try again when it finishes.")
    await forget_all_sign_ins(get_settings())
    return _profile_out()


@app.get("/api/runs/{run_id}", response_model=RunOut)
def get_run(run_id: int, request: Request, slug: str | None = None, db: Session = Depends(get_session)):
    _check_run_access(request, run_id, slug)
    run, task = _get_run(run_id, db)
    return _run_out(run, task.slug)


@app.get("/api/runs/{run_id}/steps", response_model=list[StepOut])
def get_steps(run_id: int, request: Request, slug: str | None = None, db: Session = Depends(get_session)):
    _check_run_access(request, run_id, slug)
    _get_run(run_id, db)
    steps = db.exec(select(Step).where(Step.run_id == run_id).order_by(col(Step.index))).all()
    return [StepOut(index=s.index, kind=s.kind, text=s.text, url=s.url) for s in steps]


@app.get("/api/runs/{run_id}/frame")
def get_frame(run_id: int, request: Request, slug: str | None = None):
    """The last screen of a run: live if it is running, else the one saved when it ended."""
    _check_run_access(request, run_id, slug)
    session = get_manager().get(run_id)
    if session and session.last_frame:
        return session.last_frame
    path = frame_path(run_id)
    if not path.exists():
        raise HTTPException(404, "No picture from this run")
    return json.loads(path.read_text())


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: int, body: ResumeIn, request: Request, slug: str | None = None):
    _check_run_access(request, run_id, slug)
    session = get_manager().get(run_id)
    if not session or not session.resume(body.note):
        raise HTTPException(409, "This run is not waiting for you")
    return {"ok": True}


@app.post("/api/runs/{run_id}/cancel")
def cancel_run(run_id: int, request: Request, slug: str | None = None):
    _check_run_access(request, run_id, slug)
    if not get_manager().cancel(run_id):
        raise HTTPException(409, "This run is not active")
    return {"ok": True}


# ---------- live channel ----------


@app.websocket("/ws/runs/{run_id}")
async def run_socket(ws: WebSocket, run_id: int, slug: str | None = Query(default=None)):
    await ws.accept()
    try:
        _check_run_access(ws, run_id, slug)
    except HTTPException:
        await ws.send_json({"type": "gone"})
        await ws.close()
        return
    session = get_manager().get(run_id)
    if session is None:
        await ws.send_json({"type": "gone"})
        await ws.close()
        return

    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    for event in session.snapshot():
        queue.put_nowait(event)
    session.subscribers.add(queue)

    async def sender():
        while True:
            event = await queue.get()
            await ws.send_text(json.dumps(event, default=str))
            if event["type"] == "end":
                return

    async def receiver():
        while True:
            msg = await ws.receive_json()
            # The person may only drive the browser while the agent has handed it over.
            if session.status != "waiting_for_user" or not session.live:
                continue
            live, kind = session.live, msg.get("type")
            with contextlib.suppress(Exception):
                if kind == "mouse":
                    await live.mouse(
                        msg["action"],
                        float(msg["x"]),
                        float(msg["y"]),
                        msg.get("button", "left"),
                        int(msg.get("clickCount", 1)),
                    )
                elif kind == "wheel":
                    await live.wheel(float(msg["x"]), float(msg["y"]), float(msg["dx"]), float(msg["dy"]))
                elif kind == "key":
                    await live.key(
                        msg["action"],
                        msg["key"],
                        msg.get("code", ""),
                        int(msg.get("keyCode", 0)),
                        int(msg.get("modifiers", 0)),
                        msg.get("text", ""),
                    )
                elif kind == "text":
                    await live.insert_text(str(msg["text"])[:2000])

    send_task = asyncio.create_task(sender())
    recv_task = asyncio.create_task(receiver())
    try:
        await asyncio.wait({send_task, recv_task}, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        session.subscribers.discard(queue)
        for t in (send_task, recv_task):
            t.cancel()
        with contextlib.suppress(Exception):
            await ws.close()


# ---------- frontend (built React app) ----------

if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith(("api/", "ws/")):
        raise HTTPException(404)
    file = FRONTEND_DIST / path
    if path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
        return FileResponse(file)
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        # Always check for a fresh page, so a rebuilt frontend shows up on the next load.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return {"message": "TaskLink API is running. Build the frontend: cd frontend && npm run build"}
