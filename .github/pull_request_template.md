Closes #

## What changes for the club

<!-- One or two sentences: what a member or a cafe visitor will see differently. -->

## Checks

<!-- A green `checks` job at the bottom of this pull request runs both builds and all tests.
     It satisfies the first item. You do not need Python or Node on your own computer.
     If `checks` is red, click "Details" and see docs/HANDOFF.md, "Read the checks result". -->

- [ ] Builds and tests: the `checks` job on this pull request is green. (On your own computer instead: `python3 build.py` and `python3 build.py --public --out web/data/portfolio.public.json` run, then `npm test` and `python3 -m unittest discover -s test -p 'test_*.py'` pass.)
- [ ] Trades: every number comes from the source quoted in the row (no invented fills)
- [ ] Trades: every number matches the trade as reported and is quoted in the row's `source`; estimates are marked
- [ ] Pages: screenshots shown in this description, before and after (TV pages at 1920x1080; web pages at 1440 wide and 390 phone width)

<!-- Last lines (the file-pr skill in .claude/skills/ explains them): what you could not check, and
     whether a plain revert undoes this change. -->
Not shown: 
Door: two-way. Blast radius: 
