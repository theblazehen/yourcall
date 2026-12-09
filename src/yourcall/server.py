"""The page: one question at a time from every registered project.

The registry is re-read on every request, so projects registered while the server runs show up
on the next poll. Questions are addressed as ``<project>/<id>``; each answer is written into
that question's own project.
"""

from __future__ import annotations

import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

import markdown

from .store import Project, Registry, YourcallError

STATIC = files("yourcall") / "static"


def md(text: str) -> str:
    return markdown.markdown(text or "", extensions=["tables", "fenced_code", "nl2br"])


def view(project: Project, item: dict) -> dict:
    return {
        "key": f"{project.name}/{item['id']}",
        "project": project.name,
        "id": item["id"],
        "title": item["title"],
        "subtitle": item.get("subtitle", ""),
        "source": item.get("source", ""),
        "context_html": md(item.get("context", "")),
        "diagram": project.diagram(item["id"]),
        "options": [
            {
                "key": o["key"],
                "label": o["label"],
                "pick": o.get("pick", False),
                "detail_html": md(o.get("detail", "")),
            }
            for o in item.get("options", [])
        ],
    }


def snapshot(registry: Registry) -> dict:
    queue, errors, last = [], [], None
    for index, project in enumerate(registry.projects()):
        try:
            items, problems = project.open_items()
            errors += problems
            queue += [(float(it.get("queued", 0)), index, it["id"], project, it) for it in items]
            answered = project.last_answered()
        except (YourcallError, OSError) as e:
            errors.append(f"{project.name}: {e}")
            continue
        if answered and (last is None or answered[0] > last[0]):
            last = (answered[0], project, answered[1])
    queue.sort(key=lambda entry: entry[:3])
    state = {
        "open": [view(project, item) for *_, project, item in queue],
        "last": None,
        "errors": errors,
    }
    if last:
        _, project, item_id = last
        try:
            title = project.answered_item(item_id)["title"]
        except (YourcallError, OSError):
            title = item_id
        state["last"] = {
            "key": f"{project.name}/{item_id}",
            "project": project.name,
            "title": title,
        }
    state["version"] = hashlib.sha1(json.dumps(state, sort_keys=True).encode()).hexdigest()
    return state


class Handler(BaseHTTPRequestHandler):
    registry: Registry

    def log_message(self, *args):
        pass

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code: int, data: object) -> None:
        self.send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send(200, (STATIC / "page.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/style.css":
            self.send(200, (STATIC / "style.css").read_bytes(), "text/css; charset=utf-8")
        elif self.path == "/api/state":
            self.send_json(200, snapshot(self.registry))
        else:
            self.send(404, b"not found", "text/plain")

    def do_POST(self):
        action = {"/api/answer": "answer", "/api/skip": "skip", "/api/undo": "undo"}.get(self.path)
        if action is None:
            return self.send(404, b"not found", "text/plain")
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            name, _, item_id = str(data["key"]).partition("/")
            project = self.registry.project(name)
            if action == "answer":
                result = project.answer(item_id, data.get("option"), data.get("text", ""))
            elif action == "skip":
                project.skip(item_id)
                result = {}
            else:
                result = project.undo(item_id)
        except (KeyError, ValueError) as e:
            return self.send_json(400, {"error": f"bad request: {e}"})
        except YourcallError as e:
            return self.send_json(409, {"error": str(e)})
        self.send_json(200, result)


def make_server(registry: Registry, host: str, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"registry": registry})
    return ThreadingHTTPServer((host, port), handler)
