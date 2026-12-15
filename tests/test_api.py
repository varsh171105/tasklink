import os
import tempfile
from types import SimpleNamespace

import pytest

_db_dir = tempfile.mkdtemp()
os.environ["TASKLINK_DATABASE_URL"] = f"sqlite:///{_db_dir}/test.db"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["TASKLINK_BROWSER"] = "chromium"  # tests never use the developer's saved profile
os.environ["TASKLINK_CHROME_PROFILE_DIR"] = f"{_db_dir}/chrome-profile"

from fastapi.testclient import TestClient  # noqa: E402

from app.agent.profile import clear_stale_lock, lock_pid  # noqa: E402
from app.agent.runner import _build_prompt, _extract_cells, _StepLogHandler  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import Task  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client():
    get_settings.cache_clear()
    with TestClient(app, client=("127.0.0.1", 50000)) as c:  # the owner, on this computer
        yield c


REMOTE = {"cf-connecting-ip": "203.0.113.7"}  # what the Cloudflare tunnel adds to a client's requests


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_create_and_fetch_task(client):
    r = client.post(
        "/api/tasks", json={"instructions": "Turn on dark mode in LinkedIn", "start_url": "linkedin.com"}
    )
    assert r.status_code == 201
    task = r.json()
    assert task["title"] == "Turn on dark mode in LinkedIn"
    assert task["start_url"] == "https://linkedin.com"
    assert task["share_url"].endswith(f"/t/{task['slug']}")
    assert task["has_replay"] is False

    r = client.get(f"/api/tasks/{task['slug']}")
    assert r.status_code == 200
    assert r.json()["slug"] == task["slug"]
    assert any(t["slug"] == task["slug"] for t in client.get("/api/tasks").json())


def test_rejects_too_short_task(client):
    assert client.post("/api/tasks", json={"instructions": "hi"}).status_code == 422


def test_unknown_task_404(client):
    assert client.get("/api/tasks/nope").status_code == 404


def test_run_needs_api_key(client):
    slug = client.post("/api/tasks", json={"instructions": "Search Wikipedia for Python"}).json()["slug"]
    r = client.post(f"/api/tasks/{slug}/runs")
    assert r.status_code == 400
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_resume_when_not_waiting(client):
    assert client.post("/api/runs/999/resume", json={}).status_code == 409


def test_step_log_parsing():
    m = _StepLogHandler.STEP.match("step 3: # Opening LinkedIn settings")
    assert m and m.group(2) == "# Opening LinkedIn settings"
    m = _StepLogHandler.STEP.match("step 4: click(12) -> TimeoutError: element gone")
    assert m and m.group(2) == "click(12)" and m.group(3) == "TimeoutError: element gone"


def test_extract_cells_and_replay_prompt():
    part = SimpleNamespace(
        part_kind="tool-call", tool_name="python", args={"code": "# Open site\nnew_tab('x')"}
    )
    other = SimpleNamespace(
        part_kind="tool-call", tool_name="request_human_help", args={"instruction": "sign in"}
    )
    result = SimpleNamespace(messages=[SimpleNamespace(parts=[part, other])])
    cells = _extract_cells(result)
    assert cells == ["# Open site\nnew_tab('x')"]

    prompt = _build_prompt(
        Task(title="t", instructions="Do it", start_url="https://a.com", replay_actions=cells)
    )
    assert "Task: Do it" in prompt and "https://a.com" in prompt and "new_tab('x')" in prompt


async def test_status_events_are_json_safe(client):
    """Regression: finished_at (a datetime) used to break the live WebSocket at the end of every run."""
    import asyncio
    import json

    from sqlmodel import Session, select

    from app.agent.runner import RunSession
    from app.db import Run, get_engine, utcnow

    slug = client.post("/api/tasks", json={"instructions": "Check JSON safety"}).json()["slug"]
    with Session(get_engine()) as db:
        task_id = db.exec(select(Task).where(Task.slug == slug)).one().id
        run = Run(task_id=task_id)
        db.add(run)
        db.commit()
        run_id = run.id
    session = RunSession(run_id=run_id, task_id=task_id, loop=asyncio.get_running_loop())
    q: asyncio.Queue = asyncio.Queue()
    session.subscribers.add(q)
    session.set_status("succeeded", result="ok", finished_at=utcnow())
    event = q.get_nowait()
    assert json.loads(json.dumps(event))["status"] == "succeeded"


def test_profile_endpoints_off_by_default(client):
    assert client.get("/api/profile").json() == {
        "enabled": False,
        "window_open": False,
        "has_saved_data": False,
    }
    assert client.post("/api/profile/open").status_code == 400
    assert client.delete("/api/profile").status_code == 400


def test_profile_lock_detection(tmp_path):
    assert lock_pid(tmp_path) is None  # no lock: free
    lock = tmp_path / "SingletonLock"
    lock.symlink_to(f"my-mac.local-{os.getpid()}")
    assert lock_pid(tmp_path) == os.getpid()  # held by a live process
    clear_stale_lock(tmp_path)
    assert lock.is_symlink()  # a live lock is never removed
    lock.unlink()
    lock.symlink_to("my-mac.local-999999")
    assert lock_pid(tmp_path) is None  # left behind by a Chrome that crashed
    clear_stale_lock(tmp_path)
    assert not lock.is_symlink()


def test_people_with_a_link_only_reach_that_task(client):
    slug = client.post("/api/tasks", json={"instructions": "Check the weather in Paris"}).json()["slug"]
    other = client.post("/api/tasks", json={"instructions": "Check the weather in Rome"}).json()["slug"]

    # Owner-only: the list of links, creating links, recipes and saved sign-ins.
    assert client.get("/api/tasks", headers=REMOTE).status_code == 403
    assert client.post("/api/tasks", json={"instructions": "Do something"}, headers=REMOTE).status_code == 403
    assert client.delete(f"/api/tasks/{slug}/replay", headers=REMOTE).status_code == 403
    assert client.get("/api/profile", headers=REMOTE).status_code == 403
    assert client.get("/api/health", headers=REMOTE).json()["owner"] is False
    assert client.get("/api/health").json()["owner"] is True

    # The task behind the link is visible.
    assert client.get(f"/api/tasks/{slug}", headers=REMOTE).status_code == 200

    from sqlmodel import Session, select

    from app.db import Run, get_engine

    with Session(get_engine()) as db:
        task_id = db.exec(select(Task).where(Task.slug == slug)).one().id
        run = Run(task_id=task_id, status="succeeded")
        db.add(run)
        db.commit()
        run_id = run.id

    # A run is reachable only together with its own task's slug; ids alone are guessable.
    assert client.get(f"/api/runs/{run_id}", headers=REMOTE).status_code == 404
    assert client.get(f"/api/runs/{run_id}?slug={other}", headers=REMOTE).status_code == 404
    assert client.get(f"/api/runs/{run_id}?slug={slug}", headers=REMOTE).status_code == 200
    assert client.get(f"/api/runs/{run_id}/steps?slug={slug}", headers=REMOTE).status_code == 200
    assert client.post(f"/api/runs/{run_id}/cancel", headers=REMOTE).status_code == 404
    assert client.get(f"/api/runs/{run_id}").status_code == 200  # the owner needs no slug


def test_the_public_port_is_never_the_owner():
    """Tunnels forward to the public port; some (like localhost.run) add no forwarding header at all."""
    get_settings.cache_clear()
    public = f"http://testserver:{get_settings().public_port}"
    with TestClient(app, base_url=public, client=("127.0.0.1", 50000)) as c:
        health = c.get("/api/health").json()
        assert health["owner"] is False
        assert c.get("/api/tasks").status_code == 403
        assert c.post("/api/tasks", json={"instructions": "Sneak a task in"}).status_code == 403
        assert c.get("/api/profile").status_code == 403
