# yourcall

yourcall is a queue of questions from your AI agents to you. An agent writes a question as a
Markdown file (context, an optional diagram, options with its recommendation) and waits; you
open one local page that shows the next question from all your projects, answer it, and it's
gone, while the agent gets your answer and carries on. It is deliberately not a ticket tracker:
no statuses, history, assignees, notes or boards, just questions waiting on you, answered and
gone. It is also just for you and your own agents: no accounts, sharing, notifications or
network service.

## Install

```sh
uv tool install git+https://github.com/theblazehen/yourcall
```

## For you

```sh
cd ~/Projects/garden-planner
yourcall init                 # register this directory as a project
yourcall serve                # http://127.0.0.1:8766/ shows every registered project
```

The page shows one question at a time: context and diagram on the left, options (with the
agent's pick marked) and a free-text box on the right. Keys: `1`–`9` pick an option,
`Ctrl+Enter` submits (plain Enter never does), `S` skips to the back of the queue, `U` undoes
your last answer. Projects registered while the server runs show up on their own.

## For agents

```sh
yourcall guide                                   # how to write a good question; read this first
yourcall ask question.md --diagram flow.svg      # prints the id, e.g. q3
yourcall wait --source my-agent                  # blocks; prints answers as JSON lines
yourcall update q3 question.md                   # replace it while it waits
yourcall update q3 --first                       # bump it to the front
yourcall withdraw q3                             # no longer needed
yourcall list                                    # what's still waiting in this project
```

The queue is first in, first out; `--first` puts a question at the front. The project is
`--project NAME`, else `$YOURCALL_PROJECT`, else the registered project containing the current
directory. See [docs/writing-cards.md](docs/writing-cards.md) for the question format.

## Where things live

Nothing is written into your project directories. yourcall follows the XDG base directories:

- `~/.config/yourcall/config.yaml`: registered projects, plus optional `host` and `port`
- `~/.local/share/yourcall/projects/<name>/`: open questions (`items/`), answered ones
  (`answered/`, kept for undo) and `answers.jsonl`
- `~/.local/state/yourcall/offsets/<name>/`: each waiting agent's read position

`yourcall projects` lists projects; `yourcall projects --remove NAME [--purge]` unregisters one.

## Develop

```sh
mise run test
mise run lint
```
