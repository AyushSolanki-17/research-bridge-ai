---
name: debug-problem
description: How to find the real cause of a bug, failing test or crash here. Read before changing code to fix it.
---

# Debug a problem

Do not change code until you can say why it fails.

1. Read the whole error, and find the first line that is ours. Search the log for its request ID.
2. Look in `docs/debugging.md` and the feature's file.
3. Repeat it with the smallest input, best as a failing test. If you cannot, add logging and say so.
4. Follow the value inwards from the entry point until it is wrong. If it worked before, use `git log -p` or `git bisect`.
5. Name one cause and test it. Change one thing at a time, and undo what did not help.
6. Fix it where it starts, not where it showed. Look for the same mistake elsewhere.
7. Prove it: the test fails without the fix and passes with it. Run `make check`.
8. Improve the message that would have made this quick. Add it to `docs/debugging.md` if it can return.

After two failed fixes, go back to step 3 and say what you ruled out. Never hide an error, weaken a test, or add a sleep or retry to make it disappear. Remove temporary logging.

If people are affected now, first undo the last change or turn the feature off.
