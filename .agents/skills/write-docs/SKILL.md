---
name: write-docs
description: How to keep this repository's knowledge base correct - feature files, architecture, decisions and debugging notes. Use whenever code changes behaviour, structure or setup, and when asked to document something.
---

# Write docs

The docs in `docs/` are how the next developer or agent learns this repository. Wrong docs are worse than none, so they change in the same commit as the code.

| What changed | Update |
|---|---|
| What a person can do | Its file in `docs/features/`, and the list in `docs/README.md` |
| A file's job, a dependency or how data flows | `docs/architecture.md` |
| A choice that is hard to undo, or that people will question | A new file in `docs/decisions/` |
| A problem that can happen again | `docs/debugging.md` |
| How to install, run or configure | `README.md` |
| Something in the plan is finished | `docs/plan.md` |

## How to write

- Open every link and run every command you write. Do not describe what you have not checked.
- Say what the code does now. Plans go in `docs/plan.md`.
- Use short sentences and common words. Explain a term the first time.
- Start with what the reader needs most. Prefer a table, an example or a small diagram to a long paragraph.
- Link to the code instead of copying it. Say a thing in one place and link to it.
- Include limits and known problems honestly.

A feature file follows the template in `docs/README.md`. It must let a stranger answer: what is it for, where does it start in the code, what are its rules, what can go wrong, and how do I check it?

## Decision file

Name it `docs/decisions/0001-short-name.md`. Do not rewrite an old decision. Add a new one and link the two.

```md
# 1. Short name

Date, and who decided.

**Problem:** what forced a choice.
**Decision:** what we do.
**Other options:** each one, and why not.
**What it costs us:** what is now harder, and when to think again.
```
