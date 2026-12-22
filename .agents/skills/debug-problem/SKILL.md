---
name: debug-problem
description: A calm, step-by-step way to find the real cause of a bug, failing test, crash or slow page here. Use when anything behaves unexpectedly, before changing any code to fix it.
---

# Debug a problem

Do not change code until you can say why it fails.

1. **Read the whole error**, including the first line of the traceback that is in our code. Use the request ID to find every log line of that request.
2. **Check the known problems** in `docs/debugging.md` and the feature's file.
3. **Make it happen again** with the smallest input you can. Better still, write it as a failing test. If you cannot repeat it, add logging and say so. Do not guess.
4. **Find where it goes wrong.** Follow the value from the entry point inwards and compare what you expect with what you see at each layer. If it worked before, look at `git log -p` for the file, or use `git bisect`.
5. **Write down one cause** and the test that would prove it wrong. Run that test. Change one thing at a time and undo what did not help.
6. **Fix the cause where it starts**, not where it showed. Look for the same mistake elsewhere.
7. **Prove it.** The new test fails without the fix and passes with it. Run every check.
8. **Help the next person.** Improve the error message or log line that would have made this quick. Add it to `docs/debugging.md` if it can happen again.

After two failed fixes, stop. Your idea of the cause is wrong, so go back to step 3 and say what you have ruled out.

Never hide an error, weaken a test, add a sleep or add a retry to make a problem disappear. Remove temporary logging before you finish.

When people are affected now, first make it safe by undoing the last change or turning the feature off, then find the cause.
