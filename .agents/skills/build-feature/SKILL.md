---
name: build-feature
description: The steps for building or changing a feature here, from reading the docs to asking for review. Use at the start of any task that adds or changes behaviour in this repository.
---

# Build a feature

1. **Understand.** Read `AGENTS.md`, `docs/architecture.md`, the feature's file in `docs/features/`, and the code you will change. Follow one existing example from its entry point to its end.
2. **Say the plan** in a few lines: what will work, which files change, and how you will check it. If a product decision is missing, ask. Do not guess.
3. **Design.** Follow the `design-code` skill. Put the rule where its data lives. If a class or pattern is new here, say which problem it solves today.
4. **Write a failing test** for the behaviour a person would notice, then the code that makes it pass. For a bug, the test must fail for the same reason as the bug.
5. **Work in small steps.** Keep every check passing. Do not mix a clean-up with new behaviour in one commit.
6. **Try it for real.** Run the app and use the feature. Also try it empty, wrong, slow and without permission.
7. **Review your own change** with the `review-change` skill, as if another person wrote it.
8. **Update the docs** with the `write-docs` skill, in the same change.
9. **Report** what works, the checks you ran with their real results, and what you did not do.

## Tests

- Name a test as a sentence about behaviour: `test_an_author_cannot_approve_their_own_review`.
- Test through the public door: a service method, a route or the screen. A test must survive a refactor.
- Use a simple fake for outside services and the clock. Never call a real service.
- Cover the refusals as well as the main path.
- A test that fails sometimes is a bug. Find the cause. Never add a retry or a sleep.
