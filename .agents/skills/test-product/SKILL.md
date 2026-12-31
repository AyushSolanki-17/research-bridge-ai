---
name: test-product
description: Test that a change really works and cannot be broken into, in the web app and in the server. Use after building or fixing something, and when asked to test, QA, attack or security-check.
---

# Test the product

`make check` proves that the code is tidy and its parts work. It does not prove that a person can use it. Believe only what you saw happen.

Use your own copy, never the person's server on port 8000 or their data, and never attack a real service.

```sh
make try                                # in research-bridge-ai: a server with its own database
make e2e api=http://127.0.0.1:8100      # in research-bridge-ui: a real browser on that server
make try api=http://127.0.0.1:8100      # in research-bridge-ui: the app, to try by hand
```

## 1. List what must be true

One line for each promise of the change, then for each line in [break-it.md](references/break-it.md) that fits it. Work through the list. Skip what the change cannot touch.

## 2. Put each line in the cheapest test that can fail

| To prove | Use | Where |
|---|---|---|
| A rule or calculation | Unit test | `tests/` in the server, `*.test.tsx` in the web app |
| Permission, saving, two changes at once | Test through a route, with the real database | `tests/` in the server |
| No value breaks an address | Nothing to write: new routes join by themselves | `tests/test_hostile_requests.py` |
| A person can finish the task | Playwright, few and long | `e2e/journeys.spec.ts` |
| A screen opens, on a phone too, and is accessible | One line in `SCREENS` | `e2e/screens.spec.ts` |
| A refusal at the browser's border | Playwright request | `e2e/safety.spec.ts` |

Find things by role and label, as a person does, and wait for what appears, never for a time. A test that never failed proves nothing: break the rule, see it fail, undo it.

## 3. Compare A and B

When you replace something that worked, run the old version (A, `main`) and the new one (B) on the same data. Compare answers, the `screen.png` files in `.e2e/`, and times. Explain each difference. To learn which version people prefer needs real people: ask, do not simulate it.

## 4. Explore by hand

Scripts find only what you thought of. Spend about 15 minutes in the running app with Claude in Chrome, or Playwright if it is missing. Open only the local address, with made-up data. Do the new task as a hurried person, then as an attacker with break-it.md. Watch the console and network. Look at each `screen.png`: is anything cut off, confusing or ugly?

## 5. Finish

A bug gets a test that fails first, then the fix, then `make check` and `make e2e` again. Never weaken a test. Report:

- what you ran and saw, and bugs fixed
- bugs left, each with steps, what happens, what should happen, and **blocks**, **should fix** or **minor**
- **what you did not test**

Then stop only the servers that you started, and run `make try-clean` in the server folder.
