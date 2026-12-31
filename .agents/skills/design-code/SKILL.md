---
name: design-code
description: Where Python code goes here, and the rules for names, errors, logs and comments. Read before writing or refactoring Python.
---

# Design code

One folder for each record, directly in the package: `tickets/`, `sprints/`. Something with its own address and actions gets its own folder. A part that exists only inside a parent stays there, such as milestones in `projects/`.

| File | Holds | Never |
|---|---|---|
| `router.py`, `tools.py` | Web routes, MCP tools: call one service method | Rules, SQL, building error answers |
| `schemas.py` | All that comes in or goes out: `CreateTicketRequest`, `UpdateTicketRequest`, `TicketResponse` | Rules |
| `service.py` | One method for each action | HTTP, SQL, creating its own repository |
| `models.py` | Frozen dataclasses and their rules | Frameworks, database, clock |
| `repository.py` | Queries, always limited to the organization | Decisions. It returns the record or `None` |
| `exceptions.py`, `dependencies.py` | Our errors. Building the services | |
| `<name>_client.py` | One outside service. Its names and errors stop here | Rules |

Tables are in `database/tables/`, next to `database/migrations/`. Only repositories import them, and each table is described once. Shared technical code is in `core/`, which imports no record folder. Folders import each other in one direction, never in a circle, and never another folder's repository.

## Principles

- **One job:** a class or function has one reason to change. If you need "and" to describe it, split it.
- **Open for extension:** new work adds a folder, class, event or port. A growing `if kind == ...` chain becomes a table or one class for each kind.
- **Substitution:** every class behind a `Protocol` keeps the same promise and passes the same tests.
- **Small interfaces:** a `Protocol` has one to three methods and belongs to the code that asks.
- **Dependency inversion:** a class gets its repository, client and clock through its constructor. It never creates them.
- **Objects protect themselves:** data and its rules live together, `ticket.move_to(...)`, and a wrong state cannot be built. Compose, do not inherit, except for errors.
- **DRY:** one rule or table, one place. Code that only looks alike may stay apart.
- **KISS:** no layer, option or pattern without a problem that exists today. Name the pattern you use in the class docstring.

## Rules

- **Size:** file 300 lines, function 40, class 15 methods. Never use `noqa` for size.
- **Names:** backend words, never screens: no `home`, `page`, `card`. No `utils`, `helpers`, `common`, `manager`. `get` returns or raises, `find` may return `None`.
- **Types:** no bare `dict` or `Any` past the edge. Make a small class.
- **Errors:** raise our own, saying what happened and what to do. The class name becomes the public `code`. Never hide one, return `(result, error)`, or raise `HTTPException` in a service. Catch only what you can handle, with `raise ... from error`.
- **SQL:** build queries from the columns in `database/tables/`. Never write SQL by hand or join text into it. Only `database/` may, for commands without a typed form.
- **Fast:** a list costs a fixed number of queries: read what belongs to all rows with `is_one_of(column, ids)`, never inside a loop. Save many rows in one call. Look up in a `dict` or `set`, not in a list. Count and filter in the database.
- **Safe:** find the caller and check the size before reading a body. Limit every list, file and unpacked archive. Put outside text into other formats only through their encoder (`json.dumps`). A check that a later write depends on needs a lock or a unique rule. Hold no lock while waiting for another service.
- **Private limits:** an answer never names a limit that protects the server (attempts, rates, sizes). Rules for what a person types may, so that they can fix it.
- **Logs:** a service logs once, with IDs, each change that no history table keeps. Always sign-ins, roles, keys and tokens. Never keys, prompts or private text.
- **Comments:** at most 2 lines, and why, not what. Docstrings are short and list `Raises:`.
- **Routes** that use the database are `def`, not `async def`.

`make check` tests the sizes, names, layers, tables and import circles, and says how to fix each. Fix the code. Never add to `tests/known_problems.txt`.

## Open only when needed

- [example.py](references/example.py): the shape in code. Skip it if a neighbouring folder already shows it.
- [patterns.md](references/patterns.md): choosing a pattern, or splitting a class that is too big.
- [new-folder.md](references/new-folder.md): adding a record folder, table, event or port.
- [errors-and-logs.md](references/errors-and-logs.md): choosing an error, or work in jobs, MCP and outside calls.
