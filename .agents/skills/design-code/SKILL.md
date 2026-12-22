---
name: design-code
description: How Python code is structured here - where code goes, classes, design patterns, naming, errors and logs. Use before writing or refactoring any Python in this repository, and when choosing a class, pattern or file.
---

# Design code

The test for every choice: a developer who has never seen this file must be able to find and fix a bug in it at midnight.

## Where code goes

One folder for each area of the product, such as `projects/` or `tickets/`. Create a file only when it has content.

| File | Holds | Must not |
|---|---|---|
| `routes.py` | HTTP: read the request, call one service method, return the result | Hold rules or SQL |
| `service.py` | Use cases: one public method for each thing a person or agent can do | Know about HTTP |
| `models.py` | Domain objects and the rules about them | Import a framework, the database or the network |
| `store.py` | All reading and writing for one kind of record | Decide anything |
| `errors.py` | The errors this area can raise | |

Imports go one way: `routes` to `service` to `models`. `store` may import `models`. Nothing imports `routes`. One area uses another only through its service.

A small library or script does not need all of these. Keep the direction and leave out the layers.

## Classes

- **Rules live with the data they protect.** Write `ticket.approve()`, not `if ticket.state == ...` in three places. An object must never be able to exist in a wrong state.
- **Pass in what a class needs** through its constructor. Never create a database, client or clock inside a method.
- **Build on parts, not parents.** Use inheritance only for errors and where a framework requires it.
- **One reason to change.** If you need "and" to describe a class, split it.
- Use `@dataclass(frozen=True, slots=True)` for values, `StrEnum` for fixed choices, and Pydantic only for data entering or leaving the program.
- Use a plain function when there is nothing to remember between calls. A class with only `__init__` and one method should be a function.

## Patterns

Use a pattern when you have the problem in the middle column today. Name it in the docstring, so a reader can recognise it.

| Pattern | Use it when | Do not use it when |
|---|---|---|
| Service | Web routes, MCP tools and agents need the same action | It would only pass the call on |
| Repository (`store.py`) | Records are saved. One for each kind of record | You want one generic store for everything |
| Unit of work | Several changes must all happen or none | One statement does it |
| State machine | A record moves through fixed steps | There are two states and one move |
| Adapter | You call an outside service, such as OpenAlex or an AI provider. Its names and errors stop here | The code is ours |
| Strategy, with a `Protocol` | Two real ways to do one thing exist now, or an outside service needs a fake in tests | "We may need another one later" |
| Factory function | Building an object takes several steps or choices | The constructor is enough |
| Events | One action must start work in another area without depending on it | A direct call is clear |

Avoid singletons, global state, abstract base classes with one child, and anything named `Manager`, `Helper`, `Utils` or `Base`.

[references/example.py](references/example.py) shows these together in one short file. Copy its shape.

## Readable code

- Names say what a thing is in the product's own words: `overdue_tickets`, not `data`, `res` or `tmp`. Functions are verbs. Booleans read as a fact: `is_blocked`.
- A function does one thing at one level of detail, and usually fits on a screen. Handle the refusals first, then the main path without nesting.
- One statement on a line. No nested conditional expressions, no comprehension with more than one condition, no clever tricks.
- Everything has types. No `Any` or bare `dict` past the edge of the program. Give the data a class.
- Every module, public class and public function has a docstring that says what it promises and which errors it raises. Skip it only when the name already says everything.
- Comments explain why. If a comment explains what, rename or split the code.
- Name every number that has a meaning.

## Errors

- Raise an error of our own that says what happened, to which record, and what to do next: `PaperNotFound("OpenAlex has no paper W123. Check the ID.")`.
- Catch only an error you can handle. Add context and keep the cause with `raise ... from error`.
- Never write `except Exception: pass`, return `None` to hide a failure, or continue with half a result silently.
- Turn errors into HTTP answers in one place, never in each route.

## Logs

- Use `logging.getLogger(__name__)`. Never `print` in the product.
- Log one line when a use case changes something, with its IDs: `logger.info("ticket approved", extra={"ticket_id": ticket.id})`.
- Log an error once, where it is handled, with its traceback.
- In a server, every log line and error answer has the request ID, so one search shows the whole story.
- Never log keys, private text, prompts or paper content.
