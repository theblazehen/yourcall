"""yourcall: questions from your agents, answered by you, one at a time."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .store import Registry, YourcallError, parse_item


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise YourcallError(f"can't read {path}: {e.strerror}") from e


def _diagram(path: str | None) -> str | None:
    if path is None:
        return None
    svg = _read(path)
    if "<svg" not in svg:
        raise YourcallError(f"{path} doesn't look like an SVG")
    return svg


def cmd_init(args, reg: Registry) -> None:
    project, created = reg.register(Path.cwd(), args.name)
    verb = "Registered" if created else "Already registered:"
    print(f"{verb} {project.path} as project {project.name}")


def cmd_ask(args, reg: Registry) -> None:
    project = reg.resolve(args.project)
    item = parse_item(_read(args.file))
    print(project.ask(item, diagram=_diagram(args.diagram), first=args.first))


def cmd_update(args, reg: Registry) -> None:
    if args.file is None and args.diagram is None and not args.first:
        raise YourcallError("nothing to update: give a FILE, --diagram or --first")
    project = reg.resolve(args.project)
    new = parse_item(_read(args.file)) if args.file is not None else None
    project.update(args.id, new, diagram=_diagram(args.diagram), first=args.first)


def cmd_withdraw(args, reg: Registry) -> None:
    reg.resolve(args.project).withdraw(args.id)


def cmd_wait(args, reg: Registry) -> int:
    project = reg.resolve(args.project)
    try:
        records = project.wait(source=args.source, timeout=args.timeout)
    except KeyboardInterrupt:
        return 130
    for record in records:
        print(json.dumps(record, ensure_ascii=False), flush=True)
    return 0 if records else 1


def cmd_list(args, reg: Registry) -> None:
    items, errors = reg.resolve(args.project).open_items()
    for item in items:
        source = f"  ({item['source']})" if item.get("source") else ""
        print(f"{item['id']}\t{item['title']}{source}")
    for error in errors:
        print(f"yourcall: {error}", file=sys.stderr)


def cmd_serve(args, reg: Registry) -> None:
    from .server import make_server

    host, port = reg.host_port()
    host, port = args.host or host, args.port or port
    server = make_server(reg, host, port)
    names = ", ".join(p.name for p in reg.projects()) or "no projects yet"
    print(f"yourcall on http://{host}:{server.server_address[1]}/ ({names})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def cmd_projects(args, reg: Registry) -> None:
    if args.remove:
        project = reg.remove(args.remove, purge=args.purge)
        kept = "deleted its questions and answers" if args.purge else f"data kept in {project.root}"
        print(f"Removed project {project.name} ({kept})")
        return
    if args.purge:
        raise YourcallError("--purge only goes with --remove NAME")
    for project in reg.projects():
        try:
            count = f"{len(project.open_items()[0])} open"
        except YourcallError as e:
            count = str(e)
        print(f"{project.name}\t{project.path}\t{count}")


def cmd_guide(args, reg: Registry) -> None:
    print((files("yourcall") / "writing-cards.md").read_text(encoding="utf-8"), end="")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="yourcall",
        description="A queue of questions from your agents, answered by you, one at a time.",
    )
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    proj = argparse.ArgumentParser(add_help=False)
    proj.add_argument(
        "--project",
        metavar="NAME",
        help="project to use (default: $YOURCALL_PROJECT, else the one registered for cwd)",
    )

    s = sub.add_parser("init", help="register the current directory as a project")
    s.add_argument("--name", help="project name (default: the directory name)")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("ask", parents=[proj], help="queue a question (Markdown with front matter)")
    s.add_argument("file", metavar="FILE|-")
    s.add_argument("--diagram", metavar="SVG", help="an SVG diagram to show above the context")
    s.add_argument("--first", action="store_true", help="put it at the front of the queue")
    s.set_defaults(func=cmd_ask)

    s = sub.add_parser("update", parents=[proj], help="replace an open question, or bump it")
    s.add_argument("id")
    s.add_argument("file", metavar="FILE|-", nargs="?")
    s.add_argument("--diagram", metavar="SVG", help="replace the diagram")
    s.add_argument("--first", action="store_true", help="move it to the front of the queue")
    s.set_defaults(func=cmd_update)

    s = sub.add_parser("withdraw", parents=[proj], help="take back an open question")
    s.add_argument("id")
    s.set_defaults(func=cmd_withdraw)

    s = sub.add_parser(
        "wait", parents=[proj], help="block until new answers arrive; print JSON lines"
    )
    s.add_argument(
        "--source",
        metavar="NAME",
        help="only answers to questions from this source (also the read position's name)",
    )
    s.add_argument(
        "--timeout", type=float, metavar="SECONDS", help="give up after this long (exit status 1)"
    )
    s.set_defaults(func=cmd_wait)

    s = sub.add_parser("list", parents=[proj], help="open questions, one per line, in queue order")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("serve", help="serve the page for every registered project")
    s.add_argument("--host", help="default: config host, else 127.0.0.1")
    s.add_argument("--port", type=int, help="default: config port, else 8766")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("projects", help="list registered projects")
    s.add_argument("--remove", metavar="NAME", help="unregister a project (keeps its data)")
    s.add_argument("--purge", action="store_true", help="with --remove: also delete its data")
    s.set_defaults(func=cmd_projects)

    s = sub.add_parser("guide", help="print the guide for agents writing questions")
    s.set_defaults(func=cmd_guide)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args, Registry()) or 0
    except YourcallError as e:
        print(f"yourcall: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
