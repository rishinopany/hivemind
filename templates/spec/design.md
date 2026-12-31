# Design

<!-- Keep the sections your archetype needs (see the archetype matrix in `hive guide spec`);
     DELETE the rest — don't leave empty stubs or "...". Lean beats complete. -->

## Overview
<!-- keep for: all -->
Only what is **new/changing** and how it attaches to the existing system. Do NOT
re-explain the comb architecture — point to the comb `overview.md` (already
in primed context) for anything unchanged.

## Architecture
<!-- keep for: feature, infra, migration (drop for bugfix/chore unless arch changes) -->
Reference the overview's diagram. Draw a **delta** diagram (ASCII/mermaid) ONLY if
this change alters architecture; don't redraw the whole comb. + key decisions.

## Components and Interfaces
<!-- keep for: all — this is the core that guides implementation -->
### <Component>
- **File path:** `path/to/file`
- **Interface/class:** `Name`
- **Key methods / logic flow:** ...
- **Design considerations:** ...

## Data Models
<!-- keep for: feature, migration (From→To). DROP for infra/bugfix/chore. -->
| Field | Type | Description |
|-------|------|-------------|
| ... | ... | ... |

## Error Handling
<!-- keep for: feature, bugfix. DROP for infra/migration/chore unless relevant. -->
- <scenario>: <how handled>

## Testing Strategy
<!-- keep for: all -->
- Unit: ...
- Integration: ...

## Implementation Phases
<!-- keep for: feature, infra, migration. DROP for bugfix/chore (usually one phase). -->
### Phase 1: <Name>
1. ...
**Deployable/testable:** ...

## Risks
<!-- keep for: feature, infra, migration. Optional for bugfix/chore. -->
| Risk | Mitigation |
|------|------------|
| ... | ... |
