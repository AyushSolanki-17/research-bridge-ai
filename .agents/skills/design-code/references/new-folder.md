# Add a record folder

1. Create only the files that have content, in this order: `models.py`, `exceptions.py`, table and migration, `repository.py`, `service.py`, `dependencies.py`, `schemas.py`, `router.py`.
2. **Table:** describe it once in `database/tables/<record>.py`, with `organization_id`. Create the migration with `make migration`. A migration never imports from `tables/`.
3. **Register** the router in `registry.py`. Until that file exists, in `_include_routers` in the app file.
4. **Test** through the service or a route: the main path, each refusal, and another organization being refused.

## When two folders need each other

Import in one direction only. For the other direction choose the first that fits:

| Need | Use | Example |
|---|---|---|
| Something must happen after a change | Event. It runs in the same transaction | `RunReceived`: agent tasks list the run |
| A question that the other folder must answer | Port: a `Protocol` with one to three methods, in the folder that asks | `sprints` asks `SprintProgress`, `tickets` answers |

A port is also right when two real answers exist, such as local and password sign-in. "Maybe later" is not a reason.
