# Research Bridge AI: agent instructions

The Python backend that finds papers and follows their citations. It is a library with a small web server on top.

## How to work

1. Read [docs/plan.md](docs/plan.md) and take the next open item, unless the user asks for something else.
2. Say what will work when you are done and how you will check it.
3. Build the smallest version that works from start to finish, following the [code standard](#code-standard).
4. Review your own change, then run every check below. Report what you ran and what failed.
5. Update the docs, then stop. Do not start the next item without being asked.

Commit and push only when the user asks. Use Conventional Commits, such as `feat(search): find papers by DOI`. Run `git config core.hooksPath .githooks` once in a new clone to turn on the [hook](.githooks/commit-msg) that refuses other messages, and GitHub checks each pull request's title and commits. Never skip it with `--no-verify`.

## Code standard

A developer who has never seen the code must be able to find and fix a bug in it at midnight. The rules are in short skills in `.agents/skills/`. Read one when you reach its step, not all at the start, and open its reference files only when it tells you to.

| Skill | Use it |
|---|---|
| [build-feature](.agents/skills/build-feature/SKILL.md) | At the start of any change |
| [design-code](.agents/skills/design-code/SKILL.md) | Before writing code: folders, files, names, sizes, errors and logs |
| [debug-problem](.agents/skills/debug-problem/SKILL.md) | When something behaves unexpectedly |
| [review-change](.agents/skills/review-change/SKILL.md) | Before a commit, a pull request or a request for review |
| [write-docs](.agents/skills/write-docs/SKILL.md) | When behaviour, structure or setup changes |

- Never hide an error or weaken a test, a type or a lint rule to make a check pass. `tests/known_problems.txt` lists old structure problems: lines are only removed.
- Add a dependency only when the current work needs it. No empty folders, placeholders or dead code.
- Tests never call real services.

## Rules for this repository

- This repository is public. Its files, comments, tests and commit messages must make sense on their own. Write only about features described here.
- `openalex.py` holds all OpenAlex knowledge. `api.py` only turns web requests into calls to it.
- The library must work without FastAPI installed. Only `api.py` and the `workspace` folder may import it.
- `workspace/` is the server for projects, tickets and sprints. The library never imports it. Every record carries an organization ID, and each feature has a test where another organization is refused.
- Unknown is not zero. Keep missing values as `None`.
- A citation means one paper refers to another. Never call it support, agreement or influence.
- Say when a result is incomplete. Never drop papers silently.
- Never log API keys.
- Speed comes from fewer and smaller requests. Move code to Rust only after a measurement shows that computing is the slow part.

## Knowledge base (mandatory)

The docs are part of the code. A change is not finished until they match it.

- Every feature has its own file in `docs/features/`, listed in [docs/README.md](docs/README.md). Use the template there.
- Before changing a feature, read its file. After changing it, update the file in the same commit.
- A new feature gets its file in the same commit as its first working code. A removed feature loses its file.
- Record what the code does now, including limits and known problems. Plans belong in [docs/plan.md](docs/plan.md).
- When a plan item is done, mark it there and link its feature file.
- Update [docs/architecture.md](docs/architecture.md) when a file, dependency or data flow changes.
- Add a problem that can happen again to [docs/debugging.md](docs/debugging.md).
- Record a choice that is hard to undo as a file in `docs/decisions/`.

## Checks

```sh
make check   # runs all of these
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```
