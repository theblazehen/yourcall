# yourcall

Your AI agents queue their questions for you; you answer them one at a time on a local page,
and each answer goes straight back to the agent that asked.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img alt="yourcall showing one question from a homelab project: a diagram of the photo backup, the context, and three options with the agent's pick marked" src="docs/screenshot-light.png">
</picture>

## What it is

An agent that needs your decision writes the question as a Markdown file: what the thing is,
why it needs you, an optional diagram, and a few options with the one it recommends. It runs
`yourcall ask`, then `yourcall wait`. You open the page, see the next question from any of your
projects, pick an option or write your own answer, and press Ctrl+Enter. The question disappears,
`wait` prints your answer, and the agent carries on.

What it deliberately isn't:

- **A tracker.** There are no statuses, history, assignees, comments or boards. A question is
  waiting on you, or it's answered and gone. You can undo your last answer.
- **For a team.** It's one person and their own agents, on one machine. No accounts, sharing,
  notifications or network service; the page listens on 127.0.0.1.

## Install

With [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/theblazehen/yourcall
```

With Nix:

```sh
nix profile install github:theblazehen/yourcall
nix run github:theblazehen/yourcall -- serve     # or just run it
```

It needs Python 3.11 or later and runs on Linux and macOS.

## Quick start

For you, once per project and once per session:

```sh
cd ~/code/blog
yourcall init         # register this directory as a project named "blog"
yourcall serve        # open http://127.0.0.1:8766/
```

`serve` shows every registered project in one queue, oldest question first, and picks up
projects you register while it runs. On the page, `1`–`9` picks an option, `Ctrl+Enter` submits
(plain Enter never does), `S` sends the question to the back of the queue and `U` undoes your
last answer.

For agents, from anywhere inside a registered directory:

```sh
yourcall guide                                   # how to write a question; read it once
yourcall ask question.md --diagram flow.svg      # prints the question's id, e.g. q3
yourcall wait --source my-agent                  # blocks until you answer
```

Point your agent at `yourcall guide` (for example in its `AGENTS.md`) and it has everything it
needs.

## Questions

A question is Markdown with YAML front matter. The body is the context.

```markdown
---
title: Publish the Postgres post on Thursday, or wait for the benchmark?
subtitle: draft "Why our slowest query got 40x faster"
source: writer-agent
options:
  - key: thursday
    label: Publish Thursday
    detail: Goes out with the numbers from your laptop.
  - key: wait
    label: Wait for the benchmark
    detail: About a week later, with numbers from the test server.
    pick: true
---
The draft is finished. Its numbers come from your laptop; the benchmark on the test server
runs over the weekend.
```

Only `title` is required. `pick: true` marks the agent's recommendation. A diagram is a separate
SVG passed with `--diagram`; it can use the page's colour variables (`var(--fg)`,
`var(--accent)`, `var(--c1)` … `var(--c6)` and others) so it suits light and dark mode.
[docs/writing-cards.md](docs/writing-cards.md), also printed by `yourcall guide`, covers how to
write a question that's quick to answer.

Questions are first in, first out. While a question waits, its agent can change it:

```sh
yourcall update q3 question.md     # replace it; the page says it changed
yourcall update q3 --first         # move it to the front
yourcall withdraw q3               # no longer needed
yourcall list                      # what's still waiting in this project
```

`yourcall ask --first` puts a new question at the front.

## Answers

`yourcall wait` blocks until there are answers it hasn't printed yet, prints one JSON line per
answer and exits:

```json
{"at": "2026-12-09T16:21:09+02:00", "project": "blog", "id": "q3", "title": "Publish the Postgres post on Thursday, or wait for the benchmark?", "source": "writer-agent", "option": "wait", "option_label": "Wait for the benchmark", "text": "Wait, and add the server specs."}
```

- `option` is the key you picked and `text` is what you wrote; either can be missing.
- A line with `"undone": true` means you took that answer back. The question is back at the front
  of the queue, and a new answer will follow.
- `--source NAME` returns only answers to questions with that `source`, and keeps its own read
  position, so several agents in one project each see their own answers once.
- `--timeout SECONDS` gives up with exit status 1. Errors exit with status 2.

## Projects and files

The project for a command is `--project NAME`, else `$YOURCALL_PROJECT`, else the registered
directory that contains the current one (the deepest, if they nest). `yourcall projects` lists
them; `yourcall projects --remove NAME` unregisters one and keeps its files, `--purge` deletes
them too.

Nothing is written into your project directories. yourcall uses the XDG base directories:

| Path | Holds |
| --- | --- |
| `~/.config/yourcall/config.yaml` | registered projects; optional `host` and `port` for `serve` |
| `~/.local/share/yourcall/projects/<name>/` | waiting questions in `items/`, answered ones in `answered/`, and `answers.jsonl` |
| `~/.local/state/yourcall/offsets/<name>/` | each waiting agent's read position |

`XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_STATE_HOME` move them. Writes are locked and atomic,
so agents and the page can work on the same project at once.

## Development

```sh
mise run test     # pytest
mise run lint     # ruff check and format check
mise run serve
```

[CONTRIBUTING.md](CONTRIBUTING.md) explains how releases are made. The README screenshots come
from `docs/demo/screenshots.sh`.

## License

yourcall is licensed under [AGPL-3.0-or-later](LICENSE).
