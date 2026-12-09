import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from yourcall.server import make_server
from yourcall.store import Dirs, Registry, YourcallError, parse_item


@pytest.fixture
def env(tmp_path, monkeypatch):
    for var, sub in (
        ("XDG_CONFIG_HOME", "cfg"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_STATE_HOME", "st"),
    ):
        monkeypatch.setenv(var, str(tmp_path / sub))
    monkeypatch.delenv("YOURCALL_PROJECT", raising=False)
    return tmp_path


@pytest.fixture
def reg(env):
    return Registry()


def make_project(reg, env, name):
    path = env / "work" / name
    path.mkdir(parents=True)
    return reg.register(path)[0]


def q(title, source=None, **extra):
    item = {"title": title, "options": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}]}
    if source:
        item["source"] = source
    return {**item, **extra}


def ids(project):
    return [i["id"] for i in project.open_items()[0]]


@pytest.fixture
def server(reg):
    srv = make_server(reg, "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            base + path, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.load(res)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    yield call
    srv.shutdown()
    srv.server_close()


# --- XDG and the registry -------------------------------------------------------------------


def test_xdg_dirs_are_used_and_private(reg, env):
    project = make_project(reg, env, "garden")
    project.ask(q("Water daily?"))
    assert (env / "cfg/yourcall/config.yaml").exists()
    assert (env / "data/yourcall/projects/garden/items/q1.md").exists()
    assert (env / "data/yourcall").stat().st_mode & 0o777 == 0o700
    assert not any((env / "work/garden").iterdir())  # nothing written into the project dir
    project.answer("q1", "a")
    project.wait(timeout=0, settle=0)
    assert (env / "st/yourcall/offsets/garden/default").exists()


def test_relative_xdg_paths_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", "relative/data")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    dirs = Dirs.from_env()
    assert dirs.data == tmp_path / ".local/share/yourcall"
    assert dirs.config == tmp_path / ".config/yourcall"


def test_project_resolution_precedence(reg, env, monkeypatch):
    outer = make_project(reg, env, "site")
    inner_path = env / "work/site/blog"
    inner_path.mkdir()
    inner = reg.register(inner_path)[0]
    deep = inner_path / "posts/2026"
    deep.mkdir(parents=True)

    assert reg.resolve(cwd=deep).name == inner.name  # longest registered prefix wins
    assert reg.resolve(cwd=env / "work/site").name == outer.name
    monkeypatch.setenv("YOURCALL_PROJECT", outer.name)
    assert reg.resolve(cwd=deep).name == outer.name  # env beats cwd
    assert reg.resolve(inner.name, cwd=deep).name == inner.name  # --project beats env
    monkeypatch.delenv("YOURCALL_PROJECT")
    with pytest.raises(YourcallError):
        reg.resolve(cwd=env)


def test_register_names(reg, env):
    a = env / "one/app"
    b = env / "two/app"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert reg.register(a)[0].name == "app"
    assert reg.register(b)[0].name == "two-app"
    assert reg.register(a)[1] is False
    with pytest.raises(YourcallError):
        reg.register(env, name="app")
    reg.remove("app")
    assert [p.name for p in reg.projects()] == ["two-app"]


# --- the queue --------------------------------------------------------------------------------


def test_fifo_first_and_skip(reg, env):
    p = make_project(reg, env, "garden")
    for title in ("one", "two", "three"):
        p.ask(q(title))
    assert ids(p) == ["q1", "q2", "q3"]
    assert p.ask(q("urgent"), first=True) == "q4"
    assert ids(p) == ["q4", "q1", "q2", "q3"]
    p.update("q3", first=True)
    assert ids(p) == ["q3", "q4", "q1", "q2"]
    p.skip("q3")
    assert ids(p) == ["q4", "q1", "q2", "q3"]


def test_update_and_withdraw(reg, env):
    p = make_project(reg, env, "garden")
    p.ask(q("one"))
    p.ask(q("two"))
    p.update("q1", q("one, reworded"))
    assert ids(p) == ["q1", "q2"]  # keeps its place
    assert p.get("q1")["title"] == "one, reworded"
    with pytest.raises(YourcallError):
        p.update("q1", q("x", id="q2"))
    p.withdraw("q1")
    assert ids(p) == ["q2"]
    p.answer("q2", "b")
    with pytest.raises(YourcallError, match="already answered"):
        p.update("q2", first=True)


def test_item_file_round_trip_and_checks():
    text = "---\ntitle: Pick one?\nsource: bot\noptions:\n  - key: 1\n    label: One\n---\nWhy.\n"
    item = parse_item(text)
    assert item["options"][0]["key"] == "1"
    assert item["context"] == "Why."
    with pytest.raises(YourcallError, match="unknown field"):
        parse_item("---\ntitle: x\nkind: decide\n---\n")
    with pytest.raises(YourcallError, match="needs a title"):
        parse_item("---\nsource: bot\n---\n")
    with pytest.raises(YourcallError, match="put it in quotes"):
        parse_item("---\ntitle: x\noptions:\n  - key: yes\n    label: Yes\n---\n")


# --- the page's API -----------------------------------------------------------------------


def test_answers_go_to_their_own_project(reg, env, server):
    a = make_project(reg, env, "alpha")
    b = make_project(reg, env, "beta")
    a.ask(q("alpha first"))
    b.ask(q("beta second", source="bot"))
    a.ask(q("alpha third"))

    status, state = server("/api/state")
    assert [i["key"] for i in state["open"]] == ["alpha/q1", "beta/q1", "alpha/q2"]

    status, record = server("/api/answer", {"key": "beta/q1", "option": "b", "text": " ok "})
    assert status == 200
    assert record["option_label"] == "B" and record["text"] == "ok"
    assert a.answers_path.read_text() == ""
    [line] = b.answers_path.read_text().splitlines()
    assert json.loads(line)["id"] == "q1"
    assert ids(b) == [] and ids(a) == ["q1", "q2"]
    assert b.answered_item("q1")["answer"]["option"] == "b"

    status, state = server("/api/state")
    assert state["last"]["key"] == "beta/q1"
    status, _ = server("/api/answer", {"key": "beta/q1", "option": "a"})
    assert status == 409  # already answered


def test_skip_and_undo_via_api(reg, env, server):
    p = make_project(reg, env, "garden")
    for title in ("one", "two", "three"):
        p.ask(q(title))
    server("/api/skip", {"key": "garden/q1"})
    assert ids(p) == ["q2", "q3", "q1"]

    server("/api/answer", {"key": "garden/q2", "option": "a"})
    status, record = server("/api/undo", {"key": "garden/q2"})
    assert status == 200 and record["undone"] is True
    assert ids(p) == ["q2", "q3", "q1"]  # back at the front
    assert [
        json.loads(x).get("undone", False) for x in p.answers_path.read_text().splitlines()
    ] == [False, True]
    assert server("/api/state")[1]["last"] is None
    assert server("/api/undo", {"key": "garden/q2"})[0] == 409


def test_running_server_picks_up_new_projects(reg, env, server):
    make_project(reg, env, "alpha").ask(q("old"))
    assert len(server("/api/state")[1]["open"]) == 1
    late = make_project(Registry(), env, "late")
    late.ask(q("new"))
    assert [i["project"] for i in server("/api/state")[1]["open"]] == ["alpha", "late"]


# --- wait -------------------------------------------------------------------------------------


def test_wait_offsets_per_consumer_and_source_filter(reg, env):
    p = make_project(reg, env, "garden")
    p.ask(q("for bot", source="bot"))
    p.ask(q("for other", source="other"))
    assert p.wait(source="bot", timeout=0, settle=0) == []

    p.answer("q2", "a")
    assert p.wait(source="bot", timeout=0, settle=0) == []  # not bot's
    p.answer("q1", "b")
    assert [r["id"] for r in p.wait(source="bot", timeout=0, settle=0)] == ["q1"]
    assert p.wait(source="bot", timeout=0, settle=0) == []  # already read

    assert [r["id"] for r in p.wait(timeout=0, settle=0)] == ["q2", "q1"]  # default consumer
    assert [r["id"] for r in p.wait(source="other", timeout=0, settle=0)] == ["q2"]


def test_wait_blocks_until_answer(reg, env):
    p = make_project(reg, env, "garden")
    p.ask(q("later", source="bot"))
    timer = threading.Timer(0.3, p.answer, args=("q1", "a"))
    timer.start()
    records = p.wait(source="bot", timeout=5, settle=0, poll=0.05)
    assert [r["option"] for r in records] == ["a"]


# --- locking ----------------------------------------------------------------------------------


def _ask_many(dirs: Dirs, name: str, n: int) -> list[str]:
    project = Registry(dirs).project(name)
    return [project.ask({"title": f"question {i}"}) for i in range(n)]


def test_concurrent_asks_do_not_collide(reg, env):
    p = make_project(reg, env, "busy")
    with ProcessPoolExecutor(4) as pool:
        results = list(pool.map(_ask_many, [reg.dirs] * 4, ["busy"] * 4, [15] * 4))
    made = [i for r in results for i in r]
    assert len(made) == len(set(made)) == 60
    assert sorted(ids(p)) == sorted(made)
    assert not list(Path(p.items_dir).glob(".*"))  # no temp files left behind
