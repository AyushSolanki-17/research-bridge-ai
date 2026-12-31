# Patterns

Start from the problem. If it is not in this list, write plain code.

| Problem today | Pattern | Do not |
|---|---|---|
| Routes, MCP tools and jobs need one action | Service | Make one service for everything in a folder |
| Queries spread through the code | Repository, one for each kind of record | Write a generic base repository, or a `Protocol` for each one |
| Several changes must all happen or none | Unit of work: the request's transaction | Commit inside a service |
| A record moves through fixed steps | State machine in the model: a table of allowed steps | Check the state in services |
| An outside service's names and errors leak in | Adapter: `<name>_client.py` | Wrap our own code |
| Two real ways to do one thing exist | Strategy behind a `Protocol` | Prepare for a second way that nobody needs |
| Another folder must react to a change | Event in the same transaction | Use it where a direct call makes no circle |
| Limits, cost or caching around a client | Decorator with the same `Protocol` | Add the checks to every caller |
| Building an object takes several steps | Factory function | Use one where the constructor is enough |

Avoid singletons, global state and abstract classes with one child.

## Split a class that is too big

1. List its public methods and the fields each one uses. Methods that share fields and callers are one job.
2. Move rules about one record into its model. Services become short.
3. Move queries into the repository, and parsing into plain functions.
4. Give each remaining group its own service, named after its job: `queue_service.py`, `review_service.py`.
5. Move first, with the tests unchanged. Improve in a separate commit.
