# Contributing to Buddy

Thank you for helping. Only the maintainer can change `main`, so every change comes in as a pull request.

## Report a bug or suggest something

Open an issue. For a bug, say what you asked Buddy, what it did, what you expected, and your Windows and Python versions. Remove personal things from screenshots and logs, and never post your API key. Report security problems privately: see [SECURITY.md](SECURITY.md#report-a-security-problem).

## Send a change

1. For anything larger than a small fix, open an issue first, so no work is wasted.
2. Click **Fork** on GitHub, then clone your fork.
3. Make a branch: `git switch -c short-name-of-the-change`
4. Make the change, and add a test for it.
5. Run `py -m unittest`. All tests must pass.
6. Try it in Buddy itself: `py Buddy.pyw`
7. Commit, push to your fork, and open a pull request to `main`. Say what changed, why, and how you tested it.

The maintainer reviews it and decides whether to merge it.

## Rules

- **Safety comes first.** Follow [Rules for changing Buddy](SECURITY.md#rules-for-changing-buddy). A change that weakens a limit, skips an approval or adds remote control will not be merged.
- **Only what comes with Python.** No packages from pip.
- **Nothing personal:** no keys, names, documents, recordings or `settings.json`.
- **Only your own work,** or code whose licence allows it. Say where it came from.
- Your contribution is shared under the same [MIT licence](LICENSE) as Buddy.
- **Never test a dangerous action by doing it.** Test the decision, as `tests/test_limits.py` does.
- **Keep AI texts short.** Tool descriptions and `app/rules.txt` are sent to Gemini with every message, and every word costs tokens.
- Write simple code and plain words, in the style already there.

The table at the end of the [README](README.md#code) says what each file does.
