# Working on dev-7

Use `origin/dev-7` for integrated development. The base is the published integration line through `5507ed9`. The reviewed application changes are collected on that base so the development history excludes private machine inventories, saved work, exported reports and recovery scripts. Keep those records offline.

## Synchronization

1. Check the origin owner, repository and remote development tip. Publish only a fast-forward from the reviewed base. On remote drift or a rejected push, stop and review. Never replace another contributor's tip.
2. Use a separate linked worktree tracking `origin/dev-7` on each computer. Keep original branches, dirty files, ignored files and recovery sources in place. Do not copy credentials or a virtual environment between checkouts.
3. Compare the new HEAD and tree to the promoted objects. Confirm a clean checkout and remote match before archiving any reviewed files. Retain local archive receipts and use Git to move linked worktrees back if necessary.
4. For future development, fetch and inspect changes before a fast-forward. Review the [feature ledger](EIGHT_TASKS.md) and run the [test procedure](TESTING.md) before release. Default branch changes, release tags and branch deletion are separate decisions.
