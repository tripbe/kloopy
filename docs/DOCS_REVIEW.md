# Reviewing the documents

For any agent or person who checks Kloopy's documents. The aim: everything a document says is true for the version it
names, and a reader can follow it. **Check each statement against the code or a test result, not against another document.**

## Before you start

1. Read [CLAUDE.md](../CLAUDE.md).
2. Work in a worktree and on a branch of your own, never in the user's folder and never on `main`:
   ```bash
   git fetch origin
   git worktree add ../kloopy-docs-review -b docs-review origin/main
   ```
3. Note the commit you review (`git rev-parse --short HEAD`).
4. Ask whether a release is under way. If so, don't push anything until it is out: even a changed document can start app builds.
5. Agree on the scope: which documents, and whether you only report or also fix.

## What to check against what

| The document says | Check it against |
|---|---|
| A command or option | `kloopy/kloopy/app.py` (`add_argument`) **and the code that uses the value** |
| A button, page or menu name | The text in `kloopy/kloopy/*.py`, letter by letter |
| A firmware option, limit or default | `firmware/common/*.h`, `firmware/*/config.h`, `firmware/variants.json`, `firmware/targets.json` |
| The protocol, or bytes stored on the trackball | The firmware **and** `kloopy/kloopy/custom_channel.py` |
| What the checks and builds do | `.github/workflows/*.yml`, `packaging/` |
| "Tested on …" | The test log in [PLATFORMS.md](PLATFORMS.md). No entry there: not tested |
| What is in a version | [CHANGELOG.md](../CHANGELOG.md) and `git log` |
| A file, folder or link | Open it; for a link into a document, also check that the heading exists |

## Rules

- **A date or version in a "Status as of …" line covers everything below it.** Change it only after checking every row
  below it. If you checked only some, leave the line and report the rest.
- **"Tested" needs a test.** Reading the code, passing unit tests and the offline preview don't count as tried on a
  trackball. Never turn ⬜ into ✅ without an entry in the test log.
- **Show what an example really does.** Say so if it writes to the trackball, opens a window or needs certain firmware, and
  what kind of value it takes.
- **Don't write "all" or "full"** unless you compared the whole list.
- **Keep records as they are:** the test log, released changelog entries, decisions, security reviews. They say what was true
  then. Add a note if one is misleading.
- **One fact, one place.** Link to it instead of copying it.
- **Keep the style:** plain, short sentences, the words the app uses, lines of about 120 characters. Don't rewrite text
  that is right.
- **Nothing private:** no names, email addresses, serial numbers, home folders or local network addresses. Security holes
  that aren't fixed yet go to the user only, never into a document, issue or pull request.
- **Don't change code to fit a document.** If the code looks wrong, report it.

## What you may run

- **Fine:** `kloopy/bin/kloopy --help`, `--check` (only reads), and `--offline` with a temporary `HOME` and `XDG_CONFIG_HOME`.
- **Only after asking the user:** `--import-json`, `--switch-profile`, `--layer`, `--drag-scroll` and `--sniper`, as they
  change something on a connected trackball; `--hud`, as the user's guide may be running; `--tray`; every flash or build
  script.

## Two examples from a real review

- **A date without the check.** The status line in PLATFORMS.md was moved from 0.4.0 to 0.9.6, but the table below stayed.
  It said that firmware can't be built on Windows, while the test log on the same page had a build on Windows. Before, the
  table was old and said so. Afterwards it was wrong.
- **An option without its value.** `--switch-profile my-profile.json` was described as "Put a saved profile on the
  trackball". The help text adds that it takes the name of a file **in the profiles folder, without a path**, and opens
  Kloopy's window. Next to `--import-json my-layout.json`, which takes any path, readers would expect the same.

## Report

Start with the commit, the documents you checked and those you didn't. Then one entry per finding:

```markdown
### 1. [WRONG] Short title
- **Where:** `docs/FILE.md`, heading or line
- **It says:** the sentence
- **True is:** what the code or the log shows, with `file:line`
- **How checked:** ran it / read the code / test log entry
- **Suggestion:** the new sentence
```

| Level | Meaning |
|---|---|
| **DANGER** | Following it could lose settings, flash the wrong device or give away private data |
| **WRONG** | Not true for this version |
| **OLD** | Was true, needs an update |
| **MISSING** | The reader needs it and can't find it |
| **UNCLEAR** | True, but easy to misunderstand |

If you couldn't check something, say so. "Found nothing" is a good result if you list what you checked.

## If you also fix

1. One commit per finding or document. The message says what was wrong.
2. Read `git diff` once more: only what you meant to change, and nothing private.
3. Run the tests: some compare documents and file names with the code.
   ```bash
   cd kloopy && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
   ```
4. Show the user the report and the diff, and **ask before pushing**. Then push your branch and open a pull request. Don't
   push to `main` and don't merge it yourself.
