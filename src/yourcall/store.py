"""Storage for yourcall: the project registry, open questions, answers and consumer offsets.

Layout (XDG base directories):

- config  ``$XDG_CONFIG_HOME/yourcall/config.yaml``: host, port, ``projects: {name: {path}}``
- data    ``$XDG_DATA_HOME/yourcall/projects/<name>/``: ``items/<id>.md`` (+ ``<id>.svg``) for
          open questions, ``answered/`` for answered ones (kept so the last answer can be undone),
          ``answers.jsonl``
- state   ``$XDG_STATE_HOME/yourcall/``: ``offsets/<project>/<consumer>``, ``config.lock``

Every write takes an exclusive ``fcntl`` lock and replaces files atomically, so agents and the
server can work on the same project at once.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml

FIELDS = ("id", "title", "subtitle", "source", "options", "queued", "answer")
OPTION_FIELDS = ("key", "label", "detail", "pick")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8766


class YourcallError(Exception):
    """A user-facing error: bad input, unknown item or project."""


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def check_name(name: str, what: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise YourcallError(f"invalid {what} {name!r}: use letters, digits, '.', '_', '-'")
    return name


def make_dir(path: Path) -> Path:
    """Create ``path`` and any missing parents with mode 0700, as the XDG spec asks."""
    missing = []
    p = path
    while not p.exists():
        missing.append(p)
        p = p.parent
    for d in reversed(missing):
        with contextlib.suppress(FileExistsError):
            d.mkdir(mode=0o700)
    return path


def atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def file_lock(path: Path, shared: bool = False) -> Iterator[None]:
    make_dir(path.parent)
    # Read-write: where flock is emulated with fcntl locks (NFS), a shared lock needs read access.
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


# --- XDG base directories ----------------------------------------------------------------


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var, "")
    # The spec says relative paths are invalid and must be ignored.
    base = Path(value) if value and os.path.isabs(value) else Path.home() / default
    return base / "yourcall"


@dataclass(frozen=True)
class Dirs:
    config: Path
    data: Path
    state: Path

    @classmethod
    def from_env(cls) -> Dirs:
        return cls(
            config=_xdg("XDG_CONFIG_HOME", ".config"),
            data=_xdg("XDG_DATA_HOME", ".local/share"),
            state=_xdg("XDG_STATE_HOME", ".local/state"),
        )


# --- item files ----------------------------------------------------------------------------

_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S | re.M)


class _Dumper(yaml.SafeDumper):
    pass


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.Node:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def _yaml(data: dict) -> str:
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=10**6)


def parse_item(text: str) -> dict:
    """Parse a Markdown file with YAML front matter into a checked item; the body is ``context``."""
    m = _FRONT.match(text.lstrip("\ufeff"))
    if not m:
        raise YourcallError("a question must start with YAML front matter between '---' lines")
    try:
        item = yaml.safe_load(m[1]) or {}
    except yaml.YAMLError as e:
        raise YourcallError(f"bad front matter: {e}") from e
    if not isinstance(item, dict):
        raise YourcallError("front matter must be a mapping")
    item["context"] = m[2].strip("\n")
    return check_item(item)


def dump_item(item: dict) -> str:
    head = _yaml({k: item[k] for k in FIELDS if k in item})
    body = item.get("context", "")
    return f"---\n{head}---\n{body}\n" if body else f"---\n{head}---\n"


def _text(item: dict, key: str, required: bool = False, what: str = "a question") -> None:
    value = item.get(key)
    if value is None or value == "":
        if required:
            raise YourcallError(f"{what} needs a {key}")
        item.pop(key, None)
    elif isinstance(value, bool):
        raise YourcallError(f"{key} reads as {str(value).lower()} in YAML; put it in quotes")
    elif isinstance(value, (int, float)):
        item[key] = str(value)
    elif not isinstance(value, str):
        raise YourcallError(f"{key} must be text")


def check_item(item: dict) -> dict:
    """Validate an item dict in place and drop empty fields."""
    unknown = set(item) - {*FIELDS, "context"}
    if unknown:
        raise YourcallError(
            f"unknown field {', '.join(sorted(unknown))}; fields are: {', '.join(FIELDS[:5])}"
        )
    if "id" in item:
        item["id"] = check_name(str(item["id"]), "question id")
    _text(item, "title", required=True)
    for key in ("subtitle", "source", "context"):
        _text(item, key)
    item.setdefault("context", "")
    options = item.get("options") or []
    if not isinstance(options, list):
        raise YourcallError("options must be a list")
    keys = set()
    for opt in options:
        if not isinstance(opt, dict):
            raise YourcallError("each option needs a key and a label")
        if set(opt) - set(OPTION_FIELDS):
            raise YourcallError(f"option fields are: {', '.join(OPTION_FIELDS)}")
        for key in ("key", "label"):
            _text(opt, key, required=True, what="each option")
        _text(opt, "detail")
        if opt["key"] in keys:
            raise YourcallError(f"duplicate option key {opt['key']!r}")
        keys.add(opt["key"])
        if "pick" in opt:
            opt["pick"] = bool(opt["pick"])
    if options:
        item["options"] = options
    else:
        item.pop("options", None)
    queued = item.get("queued")
    if queued is not None and (isinstance(queued, bool) or not isinstance(queued, (int, float))):
        raise YourcallError("queued must be a number (yourcall sets it; leave it out)")
    return item


# --- one project -------------------------------------------------------------------------


class Project:
    """One project's questions. Open questions are sorted by ``queued`` (seconds since the epoch):
    asking sets it to now, so the queue is first-in-first-out; putting a question first sets it
    to minus now, which sorts ahead of everything queued normally and of earlier 'first' ones."""

    def __init__(self, name: str, dirs: Dirs, path: str | None = None):
        self.name = check_name(name, "project name")
        self.path = path
        self.root = dirs.data / "projects" / name
        self.items_dir = self.root / "items"
        self.answered_dir = self.root / "answered"
        self.answers_path = self.root / "answers.jsonl"
        self.offsets_dir = dirs.state / "offsets" / name
        self._lock_path = self.root / ".lock"

    def create(self) -> None:
        make_dir(self.items_dir)
        make_dir(self.answered_dir)
        self.answers_path.touch(exist_ok=True)

    def lock(self, shared: bool = False):
        if not self.items_dir.is_dir():
            raise YourcallError(f"project {self.name} has no data folder (run `yourcall init`)")
        return file_lock(self._lock_path, shared)

    def _path(self, item_id: str, suffix: str = ".md", folder: Path | None = None) -> Path:
        return (folder or self.items_dir) / f"{check_name(item_id, 'question id')}{suffix}"

    def _open_path(self, item_id: str) -> Path:
        path = self._path(item_id)
        if not path.exists():
            if self._path(item_id, folder=self.answered_dir).exists():
                raise YourcallError(f"{item_id} in {self.name} is already answered")
            raise YourcallError(f"no open question {item_id} in project {self.name}")
        return path

    def get(self, item_id: str) -> dict:
        item = parse_item(self._open_path(item_id).read_text(encoding="utf-8"))
        item["id"] = item_id
        return item

    def diagram(self, item_id: str) -> str | None:
        path = self._path(item_id, ".svg")
        return path.read_text(encoding="utf-8") if path.exists() else None

    def _save(self, item: dict, diagram: str | None = None) -> None:
        if diagram is not None:
            atomic_write(self._path(item["id"], ".svg"), diagram)
        atomic_write(self._path(item["id"]), dump_item(item))

    def _next_id(self) -> str:
        names = [p.stem for d in (self.items_dir, self.answered_dir) for p in d.glob("*.md")]
        numbers = [int(n[1:]) for n in names if re.fullmatch(r"q\d+", n)]
        return f"q{max(numbers, default=0) + 1}"

    # agent verbs

    def ask(self, item: dict, diagram: str | None = None, first: bool = False) -> str:
        item = check_item(dict(item))
        if "answer" in item:
            raise YourcallError("a new question can't carry an answer")
        with self.lock():
            if "id" not in item:
                item = {"id": self._next_id(), **item}
            elif any(
                self._path(item["id"], folder=d).exists()
                for d in (self.items_dir, self.answered_dir)
            ):
                raise YourcallError(f"question {item['id']} already exists in {self.name}")
            item["queued"] = -time.time() if first else time.time()
            self._save(item, diagram)
        return item["id"]

    def update(
        self,
        item_id: str,
        new: dict | None = None,
        diagram: str | None = None,
        first: bool = False,
    ) -> None:
        """Replace an open question's content and/or diagram, and/or move it to the front."""
        with self.lock():
            item = self.get(item_id)
            if new is not None:
                new = check_item(dict(new))
                if new.get("id", item_id) != item_id:
                    raise YourcallError(f"file is for question {new['id']}, not {item_id}")
                if "answer" in new:
                    raise YourcallError("an open question can't carry an answer")
                item = {**new, "id": item_id, "queued": item["queued"]}
            if first:
                item["queued"] = -time.time()
            self._save(item, diagram)

    def withdraw(self, item_id: str) -> None:
        with self.lock():
            self._open_path(item_id).unlink()
            self._path(item_id, ".svg").unlink(missing_ok=True)

    def open_items(self) -> tuple[list[dict], list[str]]:
        """Return (open questions in queue order, load errors)."""
        items, errors = [], []
        with self.lock(shared=True):
            for path in self.items_dir.glob("*.md"):
                try:
                    item = parse_item(path.read_text(encoding="utf-8"))
                    item["id"] = check_name(path.stem, "question id")
                    items.append(item)
                except (YourcallError, OSError) as e:
                    errors.append(f"{self.name}/{path.name}: {e}")
        items.sort(key=lambda it: (float(it.get("queued", 0)), it["id"]))
        return items, errors

    # person verbs (from the page)

    def _record(self, record: dict) -> dict:
        record = {k: v for k, v in record.items() if v is not None}
        with self.answers_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def answer(self, item_id: str, option: str | None, text: str = "") -> dict:
        text = (text or "").strip()
        with self.lock():
            item = self.get(item_id)
            labels = {o["key"]: o["label"] for o in item.get("options", [])}
            if option is not None and option not in labels:
                raise YourcallError(f"{item_id} has no option {option!r}")
            if option is None and not text:
                raise YourcallError("an answer needs an option or some text")
            at = now()
            item["answer"] = {"option": option, "text": text, "at": at}
            atomic_write(self._path(item_id, folder=self.answered_dir), dump_item(item))
            svg = self._path(item_id, ".svg")
            if svg.exists():
                os.replace(svg, self._path(item_id, ".svg", self.answered_dir))
            self._path(item_id).unlink()
            return self._record(
                {
                    "at": at,
                    "project": self.name,
                    "id": item_id,
                    "title": item["title"],
                    "source": item.get("source"),
                    "option": option,
                    "option_label": labels.get(option),
                    "text": text,
                }
            )

    def skip(self, item_id: str) -> None:
        with self.lock():
            item = self.get(item_id)
            item["queued"] = time.time()
            self._save(item)

    def last_answered(self) -> tuple[float, str] | None:
        """(mtime, id) of the most recently answered question that is still undoable."""
        best = None
        with os.scandir(self.answered_dir) as it:
            for entry in it:
                if entry.name.endswith(".md") and not entry.name.startswith("."):
                    mtime = entry.stat().st_mtime
                    if best is None or mtime > best[0]:
                        best = (mtime, entry.name[:-3])
        return best

    def answered_item(self, item_id: str) -> dict:
        path = self._path(item_id, folder=self.answered_dir)
        if not path.exists():
            raise YourcallError(f"{item_id} in {self.name} has no answer")
        return parse_item(path.read_text(encoding="utf-8"))

    def undo(self, item_id: str) -> dict:
        """Put an answered question back at the front of the queue."""
        with self.lock():
            path = self._path(item_id, folder=self.answered_dir)
            if not path.exists():
                raise YourcallError(f"{item_id} in {self.name} has no answer to undo")
            if self._path(item_id).exists():
                raise YourcallError(f"{item_id} in {self.name} is already open")
            item = parse_item(path.read_text(encoding="utf-8"))
            item.pop("answer", None)
            item["id"] = item_id
            item["queued"] = -time.time()
            svg = self._path(item_id, ".svg", self.answered_dir)
            if svg.exists():
                os.replace(svg, self._path(item_id, ".svg"))
            self._save(item)
            path.unlink()
            return self._record(
                {
                    "at": now(),
                    "project": self.name,
                    "id": item_id,
                    "title": item["title"],
                    "source": item.get("source"),
                    "undone": True,
                }
            )

    # answers for agents

    def _read_answers(self, pos: int) -> tuple[list[dict], int]:
        """Read complete answer lines from byte ``pos``; returns (records, new position)."""
        if not self.answers_path.exists():
            return [], 0
        with self.answers_path.open("rb") as f:
            if os.fstat(f.fileno()).st_size < pos:
                pos = 0  # file was truncated or replaced
            f.seek(pos)
            data = f.read()
        end = data.rfind(b"\n") + 1
        records = [json.loads(line) for line in data[:end].splitlines() if line.strip()]
        return records, pos + end

    def _offset_path(self, consumer: str) -> Path:
        return self.offsets_dir / check_name(consumer, "consumer name")

    def offset(self, consumer: str) -> int:
        path = self._offset_path(consumer)
        return int(path.read_text() or 0) if path.exists() else 0

    def _set_offset(self, consumer: str, pos: int) -> None:
        make_dir(self.offsets_dir)
        atomic_write(self._offset_path(consumer), str(pos))

    def wait(
        self,
        source: str | None = None,
        timeout: float | None = None,
        settle: float = 1.0,
        poll: float = 0.5,
    ) -> list[dict]:
        """Block until there are unread answers for this consumer and return them.

        The consumer is ``source`` (only answers to that source's questions count) or
        ``default``. Answers for other sources are passed over. Returns [] on timeout.
        """
        consumer = source or "default"
        deadline = None if timeout is None else time.monotonic() + timeout
        pos = self.offset(consumer)

        def mine(records: list[dict]) -> list[dict]:
            return [r for r in records if source is None or r.get("source") == source]

        while True:
            records, end = self._read_answers(pos)
            if mine(records):
                if settle:
                    time.sleep(settle)  # let a quick run of answers land together
                    records, end = self._read_answers(pos)
                self._set_offset(consumer, end)
                return mine(records)
            if end != pos:
                self._set_offset(consumer, end)
                pos = end
            if deadline is not None and time.monotonic() >= deadline:
                return []
            time.sleep(poll)


# --- the registry ---------------------------------------------------------------------------


class Registry:
    """Projects registered in config.yaml, plus server settings."""

    def __init__(self, dirs: Dirs | None = None):
        self.dirs = dirs or Dirs.from_env()
        self.config_path = self.dirs.config / "config.yaml"
        self._lock_path = self.dirs.state / "config.lock"

    def config(self) -> dict:
        if not self.config_path.exists():
            return {}
        try:
            config = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            raise YourcallError(f"{self.config_path}: {e}") from e
        if not isinstance(config, dict):
            raise YourcallError(f"{self.config_path} must be a mapping")
        return config

    def _write(self, config: dict) -> None:
        make_dir(self.dirs.config)
        atomic_write(self.config_path, _yaml(config))

    def host_port(self) -> tuple[str, int]:
        config = self.config()
        return str(config.get("host", DEFAULT_HOST)), int(config.get("port", DEFAULT_PORT))

    def entries(self) -> dict[str, dict]:
        projects = self.config().get("projects") or {}
        return {str(k): (v or {}) for k, v in projects.items()}

    def projects(self) -> list[Project]:
        return [Project(name, self.dirs, e.get("path")) for name, e in self.entries().items()]

    def project(self, name: str) -> Project:
        entry = self.entries().get(name)
        if entry is None:
            raise YourcallError(f"no project named {name!r} (see `yourcall projects`)")
        return Project(name, self.dirs, entry.get("path"))

    def resolve(self, name: str | None = None, cwd: Path | None = None) -> Project:
        """--project NAME, then $YOURCALL_PROJECT, then the registered path containing cwd."""
        name = name or os.environ.get("YOURCALL_PROJECT") or None
        if name:
            return self.project(name)
        here = (cwd or Path.cwd()).resolve()
        best: tuple[int, str] | None = None
        for project_name, entry in self.entries().items():
            path = Path(entry.get("path", "")).expanduser()
            if path.is_absolute() and here.is_relative_to(path.resolve()):
                depth = len(path.resolve().parts)
                if best is None or depth > best[0]:
                    best = (depth, project_name)
        if best is None:
            raise YourcallError(
                f"{here} is not in a registered project "
                "(run `yourcall init` here, or pass --project / set YOURCALL_PROJECT)"
            )
        return self.project(best[1])

    def register(self, path: Path, name: str | None = None) -> tuple[Project, bool]:
        """Register ``path``; returns (project, created). Re-registering a path is a no-op."""
        path = path.resolve()
        with file_lock(self._lock_path):
            config = self.config()
            projects = config.get("projects") or {}
            config["projects"] = projects
            for existing, entry in projects.items():
                if Path((entry or {}).get("path", "")) == path and name in (None, existing):
                    project = Project(existing, self.dirs, str(path))
                    project.create()
                    return project, False
            if name is not None:
                check_name(name, "project name")
                if name in projects:
                    raise YourcallError(
                        f"project name {name!r} is taken by {projects[name]['path']}"
                    )
            else:
                name = self._free_name(path, projects)
            projects[name] = {"path": str(path)}
            project = Project(name, self.dirs, str(path))
            project.create()
            self._write(config)
            return project, True

    @staticmethod
    def _free_name(path: Path, taken: dict) -> str:
        def clean(s: str) -> str:
            return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-._") or "project"

        base = clean(path.name)
        candidates = [base, f"{clean(path.parent.name)}-{base}"]
        candidates += [f"{candidates[1]}-{n}" for n in range(2, 1000)]
        return next(c for c in candidates if c not in taken)

    def remove(self, name: str, purge: bool = False) -> Project:
        """Unregister a project; its questions and answers stay unless ``purge``."""
        with file_lock(self._lock_path):
            config = self.config()
            projects = config.get("projects") or {}
            if name not in projects:
                raise YourcallError(f"no project named {name!r}")
            project = Project(name, self.dirs, (projects[name] or {}).get("path"))
            del projects[name]
            self._write(config)
        if purge:
            shutil.rmtree(project.root, ignore_errors=True)
            shutil.rmtree(project.offsets_dir, ignore_errors=True)
        return project
