# Errors and logs

Each error inherits from one shared kind. One central handler turns kinds into statuses.

| Kind | Status | When |
|---|---|---|
| `InvalidInputError` | 422 | A value cannot be used |
| `AuthenticationError` | 401 | We do not know who this is |
| `PermissionDeniedError` | 403 | We know, and they may not |
| `NotFoundError` | 404 | Not in this organization. Never say that another one has it |
| `ConflictError` | 409 | The record's state does not allow it |
| `RateLimitError` | 429 | Too many tries. Never say how many are allowed |
| `ExternalServiceError` | 502 | A service we depend on failed |

Add a class for each thing that can go wrong: `class TicketNotFound(NotFoundError)`. Its name becomes the `code` in the answer, `ticket_not_found`, so renaming it changes the API.

## Where everything may be caught

`except Exception` is allowed only at these borders:

- **Web request:** the middleware answers 500 with the request ID.
- **MCP tool:** returns a sentence the agent can act on, never a raw message.
- **Background job:** logs the error and tries again at its next turn.
- **Start-up:** wrong settings stop the server with a sentence that says what to change.

An outside call has a time limit, repeats only safe reads, and raises our own error. A refusal halfway through a batch must raise, so that the transaction undoes the first half.

## Logs

`logger.info("role changed", extra={"person_id": person.id})`. The message has no values in it, so it can be searched. Log an error once, where it is handled. WARNING: we went on, but someone should know. ERROR: a person must look.
