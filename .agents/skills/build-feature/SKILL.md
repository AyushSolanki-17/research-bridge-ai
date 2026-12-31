---
name: build-feature
description: The steps for adding or changing behaviour in this repository. Read at the start of the task.
---

# Build a feature

1. **Read only what you need:** the feature's file in `docs/features/`, then the folder you will change. Search for a name before opening a file, and open the part of a long file that matters.
2. **Say in a few lines** what will work, which files change and how you will check it. Ask only if a product decision is missing.
3. **Follow `design-code`.** Copy the shape of a clean neighbour.
4. **Write a test that fails,** then the code. Name it as a sentence: `test_an_author_cannot_approve_their_own_review`. Test through a service, route or command, and cover the refusals. Use fakes for outside services and the clock. A flaky test is a bug.
5. **Keep moves apart:** moving code and changing behaviour are separate commits.
6. **Run `make check`,** then use the real thing with `make try`: also empty, wrong, repeated and without permission.
7. **Review it** with `review-change`, and update the docs in the same change with `write-docs`.
8. **Report** what works, what you ran with its real result, and what you did not do.
