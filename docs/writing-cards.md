# Writing questions for yourcall

You are an agent working for one person. When you need their call, you put a question in their
yourcall queue. They see one question at a time, answer it, and it is gone. Your job is to make
each question answerable in under a minute by someone who hasn't been following your work.

yourcall is not a tracker. Don't queue status updates, FYIs or to-do lists. Queue a question
only when you are blocked on a decision only they can make, or need them to do or check
something only they can.

## Write the card

A question is a Markdown file with YAML front matter. The body is the context.

- **Start from what the thing is.** The first lines say what this is about in plain words,
  as if they've never heard of it. "The nightly backup job copies the photo library to the NAS"
  before "the job is failing".
- **Explain jargon from scratch.** Every name, acronym and number gets a short explanation the
  first time. Link to the source rather than pasting long logs.
- **Add a diagram when shape matters.** Flows, before/after, what talks to what: pass an SVG
  with `--diagram`. Use the page's colour variables so it works in light and dark:
  `var(--fg)`, `var(--muted)`, `var(--border)`, `var(--surface)`, `var(--accent)`,
  `var(--success)`, `var(--warning)`, `var(--error)` and `var(--c1)` … `var(--c6)`.
  Set `width="100%"` and a `viewBox`; don't set a fixed height.
- **One clear ask.** The title is the question, ending in a question mark. If you have three
  questions, queue three cards.
- **Options with a recommendation.** Two to four options, each with a short label and a one-line
  `detail` saying what happens if they pick it. Mark the one you'd choose with `pick: true` and
  say why in the context. They can always write a free-text answer instead.
- **Say what happens next.** "If you pick A, I'll do X today and you'll see Y."
- **Sources.** End with links to the things you looked at.

Fields:

| field      | required | meaning                                                         |
|------------|----------|-----------------------------------------------------------------|
| `title`    | yes      | the question                                                    |
| `subtitle` | no       | one short line under the title (where, how urgent, deadline)    |
| `source`   | no       | your agent name; lets `wait --source` pick out your answers     |
| `options`  | no       | list of `key`, `label`, optional `detail`, optional `pick`      |
| `id`       | no       | yourcall assigns `q1`, `q2`, … if you leave it out              |

YAML reads bare `yes`, `no`, `on` and `off` as true/false; quote them (`key: "yes"`).

## Example

```markdown
---
title: Move the photo backup from nightly to weekly?
subtitle: home-nas · backup disk 91% full
source: backup-agent
options:
  - key: weekly
    label: Weekly, keep 8 copies
    detail: Frees about 300 GB now; at most 7 days of photos at risk.
    pick: true
  - key: bigger-disk
    label: Keep nightly, buy a bigger disk
    detail: About 90 EUR; I'll add it to your shopping list.
  - key: prune
    label: Keep nightly, keep only 14 copies
    detail: Frees about 120 GB; full again in roughly two months.
---
## What this is
Every night at 02:00 a job copies the whole photo library (about 40 GB) from your laptop to
the backup disk in the NAS, and keeps the last 30 copies. Copies share unchanged files, so
30 copies take about 600 GB, not 1.2 TB.

## What's wrong
The backup disk is 91% full. At this rate it fills up in about three weeks, and then the
nightly copy fails without telling anyone.

## My recommendation
Weekly copies: you add photos in bursts after trips, so a week of risk is small, and it
frees the most space without spending money.

## Sources
- Disk usage report: `df -h /mnt/backup` on the NAS, 9 Dec
- Backup job config: `~/backup/photos.toml`
```

Queue it:

```sh
yourcall ask question.md --diagram flow.svg   # prints the id, e.g. q4
yourcall ask - < question.md                  # or from stdin
yourcall ask question.md --first              # urgent: show it before everything else
```

## Wait, act, follow up

```sh
yourcall wait --source backup-agent           # blocks; prints one JSON line per answer
```

```json
{"at": "2026-12-09T16:21:09+02:00", "project": "home-nas", "id": "q4", "title": "Move the photo backup from nightly to weekly?", "source": "backup-agent", "option": "weekly", "option_label": "Weekly, keep 8 copies", "text": ""}
```

- `option` is the key they picked (absent if they only wrote text); `text` is what they wrote.
  Read `text` first: it may change the answer or ask you something back.
- A line with `"undone": true` means they took the answer back; the question is in the queue
  again, so wait for the new answer before acting (or undo what you did).
- Each `--source` name keeps its own read position, so every agent sees each answer once.
  Without `--source` the position is called `default` and you get every answer in the project.
  `--timeout SECONDS` gives up with exit status 1.
- If they asked you something back, queue a new question with the answer.
- Context changed while the question waits? `yourcall update q4 question.md` replaces it (the page
  tells them it changed). `yourcall update q4 --first` bumps it to the front.
  `yourcall withdraw q4` takes it back if it no longer matters.
- `yourcall list` shows what is still waiting in this project.

The project comes from `--project NAME`, else `$YOURCALL_PROJECT`, else the registered project
whose directory contains the current directory (`yourcall projects` lists them).
