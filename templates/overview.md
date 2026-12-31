---
last-verified: YYYY-MM-DD
packages:            # one HEAD per package repo at last refresh
  <PackageName>: <short-sha>
status: stub         # stub = skeleton, not yet populated | live = real content
---

# <comb> — Overview

> One-line: what this comb is (and which workspace it maps to).

## At a glance
Fixed fact table — the first thing a fresh agent reads. Keep facts here, not
repeated in prose below.

| | |
|---|---|
| **Packages** | `<PackageName>` (lang/build) — one-line role; … |
| **Stages / accounts** | dev/alpha/prod → account IDs |
| **Triggers / schedule** | cron / event / manual; entry point |
| **Canonical docs** | design doc, threat model (links) |

## Purpose
Why this comb exists; the problem it solves. 2–4 sentences.

## What it does (capabilities)
- Bullets — one capability each. No per-package internals here.

## Architecture
Prose + **at most one** canonical ASCII diagram. **Link** design-doc diagrams
rather than reproducing them; don't both draw and link the same diagram.

## Packages
Role + entry points + key paths ONLY — 3–6 bullets per package. Do NOT put
class-level internals, method signatures, or design rationale here (that is
code-recoverable and belongs in a spec's Components section).

### <PackageName> (<language / build type>)
- Role: …
- Entry points: `path/to/entry`
- Key paths: `path/…` (the file a reader would open first)

## How it runs / triggers
Only what isn't already in At-a-glance — deploy flow, re-parse cadence, monitoring.

## Security
Design-time posture in brief; **link** the threat model / AppSec engagement as the
canonical source. Summarize, don't reproduce.

## Current state
Steady-state **snapshot** of where the comb is now. This section is **replaced,
not appended** — no PR-by-PR changelog. When a change merges, fold it into the
snapshot (see `hive guide close`) so this stays a description, not a log.
