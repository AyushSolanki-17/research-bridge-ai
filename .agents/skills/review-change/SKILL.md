---
name: review-change
description: The checklist before a commit, pull request or request for review, and for reviewing someone else's change.
---

# Review a change

Read the whole diff, tests first. Fix what you find, then read it again.

- **Right:** it does what was asked and nothing else. Empty, missing, repeated, huge and simultaneous input behave well. The tests fail if you break the code.
- **Placed:** every line is in the file that `design-code` names. No new import circle, no second description of a table.
- **Designed:** each class has one job and is given what it needs. Rules are in the model, not in services or routes. Each pattern solves a problem that you can name.
- **Small:** nothing over the size limits, no new `noqa` or line in `tests/known_problems.txt`, no dead or repeated code, no layer or option for later.
- **Readable:** honest backend names, one job for each class, short comments that say why.
- **Safe:** permission and organization are checked on the server. No SQL written by hand. No secret, private text or protective limit in code, logs, errors or tests. Two requests at the same moment cannot break a rule.
- **Survives:** no failure is hidden, half saved or able to stop a job or the server.
- **Fast:** no query, request or list search in a loop. A speed claim has a measurement. Long lists have pages. No database work in an `async` route.
- **Documented:** the docs match the code.

Report each problem with file and line, what goes wrong, and the fix, as **must fix**, **should fix** or **optional**. Say what you could not check. If there is nothing, say so.
