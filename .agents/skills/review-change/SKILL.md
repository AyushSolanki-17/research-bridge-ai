---
name: review-change
description: The checklist a change must pass here before it goes to a person for review. Use after finishing any code change, before a commit or pull request, and when asked to review someone else's change.
---

# Review a change

Read the full diff from top to bottom. Read the tests first, because they show what was intended. Fix what you find, then read it again.

**Is it right?**
- It does what the task asked, and nothing else.
- Empty, missing, repeated, very large and wrong input all behave well. So do two requests at once.
- Every failure is reported. Nothing is skipped silently.
- The tests would fail if the code were wrong. Break the code once to be sure.

**Can a stranger read it?**
- Each file, class and function has one clear job and an honest name.
- You can follow the main path without jumping between many files.
- No dead code, leftover debugging, repeated blocks or unexplained numbers.
- No layer, option or pattern without a problem it solves today. Deleting code is better than arranging it.

**Is it in the right place?**
- It follows the `design-code` skill and looks like the code around it.
- Rules are not in routes or components, and outside services stay behind their adapter.

**Is it safe?**
- Input is checked where it enters. Permission is checked on the server for every action.
- No secret or private text in code, logs, errors or tests.
- A new dependency is needed, maintained and has a licence we can use.

**Is it fast enough?**
- No query or request inside a loop. Long lists are split into pages.

**Can it be fixed at midnight?**
- An error says what failed, for which record, and what to do.
- The docs match the code.

## Reporting

For each problem give the file and line, what goes wrong with an example, and the fix. Put them in order: **must fix**, **should fix**, **optional**. Say what you checked and what you could not check. If you found nothing, say so, and do not invent problems.
