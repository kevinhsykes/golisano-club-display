---
name: file-pr
description: Open a pull request for the club site the way the club expects it, screenshots included. Use when a member asks to file, open, create or update a PR, or when a change is ready to go in.
---
<!-- Adapted from t3dotgg/tstack skills/file-pr (MIT License, Copyright (c) 2026 Theo Browne; full text in LICENSE beside this file), by way of Kevin Sykes's fleet copy. Club edits: the club's PR template, screenshots on a pr-assets branch, AGENTS.md hard rules. -->

# File PR

You are usually working for a club member who is new to GitHub. Do the Git work for them, give
them the pull request's link, and tell them when the `checks` job is green and they can merge.

## Before you open it

1. Check whether a pull request for this branch already exists (`gh pr list --head <branch>`).
   If it does, update it instead of opening a second one.
2. Bring in main first: `git fetch origin` and merge or rebase `origin/main`. Main moves several
   times a day, and a pull request that conflicts cannot merge.
3. **One change per pull request**, under about 300 changed lines not counting data files and
   test fixtures. If the work holds two ideas (a new feature and a change to an existing design,
   say), split it into two pull requests, so the club can say yes to one and no to the other. A
   change to a design someone else made always gets its own pull request. A big idea starts as a
   draft "do not merge" spike, and a fresh chat splits it (AGENTS.md, "How we aim").
4. Run the builds and tests in AGENTS.md, "Before you open a pull request". If Python or Node is
   missing, say so in the description. The `checks` job runs them all.
5. Read the diff against `origin/main` and make sure it matches the goal and nothing else.

## Title

The title becomes the commit message on main. Say what a member will see, not which code changed.

BAD

> ❌ Add tickerNews() and newsBar() to core.js and site.js

GOOD

> ✅ Website: a scrolling headline bar under the top bar (#55)

## Description

Fill `.github/pull_request_template.md`, in this order:

1. `Closes #N` (or `Part of #N`) first.
2. **What changes for the club:** one or two plain sentences. Start with the problem a member
   had, then what is different now. No list of functions or files here.

   BAD

   > ❌ `tools/snapshot_market_news.py` writes `web/data/market-news.json`; `web/core.js`
   > `agoShort()`; `tv.html`: a "Market news" slide (`?panel=news`) in the rotation...

   GOOD

   > ✅ The TV had no market news. It now has a "Market news" slide with up to five recent
   > Federal Reserve headlines, each with its topic and age.

3. **Where the numbers come from**, when the change shows or records any number: the row, the
   report, the price snapshot (AGENTS.md hard rules). Never invent one.
4. **Screenshots, inline, for every page change.** See the next section. "Tests pass" is not
   evidence that a page looks right.
5. **Checks:** tick the template's boxes that are true, with the real counts from the test run
   ("`npm test`: 110 pass"). If the test minimums in `test/expected-test-counts.json` change,
   say from what to what.
6. One line starting `Not shown:` that names what you could not check (a real phone, a real TV,
   Node not installed, a slide that only appears on some days). Write `Not shown: nothing` if so.
7. One line: `Door: one-way|two-way. Blast radius: <word>.` A page or style change is two-way
   (a revert undoes it). Recording a trade, deleting data or changing what the price refresh
   writes is one-way: name it and how to undo it.
8. Open decisions for the club, if any, under "For the club to decide". Do not decide them.
9. Last line: the model and tool that did the work, for example
   `Made with Opus 5.5 in Claude Code.` Use the model name the app shows; do not guess one.

Keep the chat history, retries and review rounds out of the description.

## Screenshots

Sizes (AGENTS.md): a TV page (`tv.html`, `board.html`) at 1920x1080 only; a web page at 1440
wide and at 390 (phone). For a change to something that already exists, show **before and
after**: take "before" on `origin/main`, "after" on your branch.

**Take them.** `python3 tools/screens.py --page <page> --out <folder>` takes every size, light
and dark, and every TV panel (`--page tv`). It needs Python and Chrome or Chromium. If this
laptop has neither, push the branch, let the `checks` job run, and download its screenshots:

```
gh run list --branch <branch> --workflow checks --limit 1
gh run download <run-id> --name screenshots --dir <folder>
```

Keep `<folder>` outside the repository or in `screens-out/` (ignored by Git). Never commit
screenshots to the pull request's branch.

**Upload them.** Put them on their own branch, `pr-assets/<your-branch>`, which is never merged
(the same as `pr-assets/day-page`). From the repository folder, with Git Bash:

```
export GIT_INDEX_FILE="$(mktemp -u)"
git --work-tree=<folder> add -A -- "*.png"
COMMIT=$(git commit-tree "$(git write-tree)" -m "Screenshots for <branch>. Not code; never merged.")
unset GIT_INDEX_FILE
git push origin "$COMMIT:refs/heads/pr-assets/<branch>"
echo "$COMMIT"
```

It adds only the PNG files (`screens.py` also keeps a browser profile in that folder) and does
not touch your working files or your branch.

**Embed them** in the description, one per line, with the commit from the last step:

```
<img src="https://raw.githubusercontent.com/kevinhsykes/golisano-club-display/<COMMIT>/<file>.png" width="700">
```

Use `width="700"` for TV and laptop shots and `width="300"` for phone shots. Put a one-line
caption above each picture: the page, the size, and any `?now=` or `?panel=` used.

**Check them.** Open the pull request page and look. If you cannot see a picture, a reviewer
cannot either. Listing file names that are only on your laptop is not a screenshot.

## Open it

```
gh pr create --base main --head <branch> --title "..." --body-file <file>
```

Before you send it, read the title, the description and every picture for a token, password,
account number or a member's personal details (AGENTS.md hard rules). The repository is public.

Then give the member the link, and tell them when `checks` is green. Never tell them to merge
while it is red. To comment on a pull request, use the `leaving-pr-comments` skill.
