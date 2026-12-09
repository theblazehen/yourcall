---
title: Switch the photo backup from nightly to weekly?
subtitle: backup disk 91% full
source: backup-agent
options:
  - key: weekly
    label: Weekly, keep 8 copies
    detail: Frees about 300 GB now. At most 7 days of new photos at risk.
    pick: true
  - key: bigger-disk
    label: Keep nightly, buy a bigger disk
    detail: About 90 EUR. I'll add it to your shopping list.
  - key: prune
    label: Keep nightly, keep only 14 copies
    detail: Frees about 120 GB. Full again in roughly two months.
---
## What this is
Every night at 02:00 a job copies your photo library (about 40 GB) from the laptop to the
backup disk in the NAS, and keeps the last 30 copies. Copies share unchanged files, so 30
copies take about 600 GB, not 1.2 TB. Once a week the NAS sends the newest copy offsite.

## What's wrong
The backup disk is 91% full. At this rate it fills up in about three weeks, and after that
the nightly copy fails without telling anyone.

## My recommendation
Weekly copies. You add photos in bursts after trips, so a week of risk is small, and it frees
the most space without spending money. If you pick it, I'll change the schedule today and
delete the oldest copies once the first weekly one has finished.

## Sources
- Disk usage on the NAS: `df -h /mnt/backup`
- Backup job settings: `backup/photos.toml`
