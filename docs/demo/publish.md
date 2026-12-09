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
The draft is finished and proofread. It explains how adding one index took the monthly
report query from 12 seconds to 0.3 seconds.

The numbers in it come from your laptop. The benchmark on the test server, with a full copy
of the data, runs over the weekend. Readers tend to ask how the numbers were measured, and
"on a laptop" invites the obvious reply.
