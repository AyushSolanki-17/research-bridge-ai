---
name: write-docs
description: Which document to update when behaviour, structure or setup changes, and how to write it.
---

# Write docs

Docs change in the same commit as the code.

| What changed | Update |
|---|---|
| What a person can do | Its file in `docs/features/`, and the list in `docs/README.md`, which has the template |
| A file's job, a dependency or a data flow | `docs/architecture.md` |
| A choice that is hard to undo | A new file in `docs/decisions/` |
| A problem that can return | `docs/debugging.md` |
| Installing, running or settings | `README.md` |
| A finished plan item | `docs/plan.md` |

- Say what the code does now, with its limits and known problems. Plans go in `docs/plan.md`.
- Run every command and open every link that you write.
- Short sentences, common words, most important first. Say a thing once and link to it.

A decision file is `docs/decisions/0001-short-name.md`: date and who decided, **Problem**, **Decision**, **Other options** and why not, **What it costs us**. Never rewrite an old one. Add a new one and link the two.
