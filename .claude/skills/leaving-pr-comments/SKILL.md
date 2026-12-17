---
name: leaving-pr-comments
description: Use whenever you leave a comment on GitHub for a club member: on a pull request, an issue, a review, or a reply to a reviewer.
---
<!-- Adapted from t3dotgg/tstack skills/leaving-pr-comments (MIT License, Copyright (c) 2026 Theo Browne; full text in LICENSE beside this file), by way of Kevin Sykes's fleet copy. Club edits: GitHub logins instead of names (D14), teaching comments. -->

# Leaving PR Comments

Start every comment you write for a member with this GitHub note:

```md
> [!NOTE]
> 🤖 **<model> responding on behalf of <github-login>**

The comment starts here.
```

- `<model>`: the model name the app shows (for example `Claude Opus 5.5`). Do not guess or
  swap in another model's name. If the app shows none, write `Claude`.
- `<github-login>`: the member's GitHub login, without `@` (an `@` notifies them). Not their
  real name: the repository is public, and a member's name appears only as a pitch presenter
  with consent (decision D14).
- Keep the attribution inside the note and the comment outside it. No horizontal rule, heading,
  signature or second attribution.

Use it on top-level comments, review comments, replies to reviewers and bots, and the
explanation you leave before you resolve or dismiss feedback. Do not use it in a pull request
description, a commit message, or text the member asked you to post word for word.

## How to write it

- Put the conclusion first: what is wrong, or what to do.
- Point at the proof: the file and line, the check, the screenshot, the number and its source.
- Say which parts you checked and which are your opinion.
- Short and plain. No thanks, no filler, no play-by-play of what you did.
- To notify someone, `@login` them once, and only with a real GitHub login. Put roles and code
  (`@reviewer`, `@types/node`) in backticks.

## When the comment teaches

Most contributors are new to GitHub. When a pull request misses a club rule, say what to do
next time and why, in a numbered list, each item pointing at its source (AGENTS.md, the
template, a decision row). Credit what was done well first, in one sentence. Write it for the
next contributor too, not only for this one.

## Before and after posting

Read the whole comment, including quotes and pictures, for a token, password, account number or
a member's personal details. Preview the Markdown so quotes and blank lines render as intended.
After posting, check that GitHub returned the comment's link. Resolve a review thread only after
your reply is posted.
