# Start here

This repository runs the Investment Club's portfolio website and the cafe TV. You do not need to
code. You work with Claude, and Claude already knows the club's rules: it reads `CLAUDE.md` and
`AGENTS.md` in this folder by itself.

## One-time setup (school laptop, about 10 minutes)

1. **Accept the GitHub invite** (email, or the bell icon on github.com) and turn on two-factor
   authentication: GitHub > Settings > Password and authentication.
2. **Install Git for Windows** from <https://git-scm.com/download/win> (keep every default).
   Claude needs it to open pull requests for you; GitHub Desktop's own copy is hidden from other
   apps. If the laptop asks for an administrator password, use the "Portable" download on the
   same page, or ask IT. The first time Claude pushes, a GitHub sign-in window opens: sign in.
3. **Install GitHub Desktop** from <https://desktop.github.com> and sign in with your GitHub account.
4. In GitHub Desktop: **File > Clone repository**, pick `golisano-club-display`, and keep the
   suggested folder (`Documents\GitHub\golisano-club-display`).
5. Open the **Claude desktop app**, sign in with your Golisano account, and click the **Code** tab.
6. Under the prompt box, choose **Local**, then **Open folder…**, and pick that folder.
7. Type: `What does this repository do, and what changed this week?`
8. When Claude asks to run a command, read what it wants to run. Common safe ones (build, tests,
   reading files) are already allowed for this folder.

If Claude says Python or Node is missing, that is fine (they are optional; it can tell you how to
install them). Without them it can still make the change: the pull request's `checks` run the
build and tests on GitHub.

## Every time

- **Before you start:** GitHub Desktop > **Fetch origin**, then **Pull**, so you have the latest.
- **Ask in plain words.** Examples:
  - `Record this trade: bought 10 GOOGL at 281.13 and sold all of RDDT, about 12:35 PM today.`
  - `The cash balance is now $406.00.`
  - `Why does the TV show a yellow banner?`
  - `Show me the trades page at phone size.`
- **Claude opens a pull request** and gives you its link. (If Claude cannot push, it will say so:
  in GitHub Desktop click **Push origin**, then **Create Pull Request**.) Open it, read "Files changed", and when
  the `checks` are green, click **Merge pull request**. The site updates in about a minute.

## When you are stuck

- Settled decisions (estimates, cash, no second review): `docs/decisions.md`
- Every site and TV address: `docs/addresses.md`
- The full manager's guide: `docs/HANDOFF.md`
- Or ask Claude: `Explain this to me like I'm new to GitHub.`
