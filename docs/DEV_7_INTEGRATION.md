# One development branch for both PCs

The proposed target is `origin/dev-7`. The verified release baseline remains `dev-6` at `c095c26` until promotion. Creating a branch does not switch the default or change an existing clone. Keep the existing laptop branch called `dev-7` and the `dev-7-local` worktree as recovery sources.

## First review

Start the new target at the verified baseline. Review `integrate/dev-7-20261218` against it. Use **Create a merge commit** to preserve both histories. Review the candidate's changes against the target, including workflow edits, dependency audits and generated asset checks. Do not publish machine exports, private data, a whole local index or settings files.

| Source | Evidence in the candidate |
| --- | --- |
| Published expansion | PR #88 brought `538b6e2` into the baseline. |
| Laptop work | The exported dev-6 and dev-7-local source trees match `16f9907` and `aa1e6c9` respectively, except for files excluded by the exporter. The tested FX line through `5287a08` contains both. |
| Laptop dev-7 | `fdbb23d` and the personal recovery at `3aa6e60` have identical committed trees. The later uncommitted nine-file edit was reviewed separately. The candidate keeps the newer artwork, dock and shared listener handling. |
| Personal recovery | `daf368f` is a merge parent. The combined Home picker keeps the newer feeds, public radio endpoints, rated recordings, paired collection navigation and local selection checks. |
| Decks | `49cc16f` supplies both skins and the self-contained source preparer. It replaces a build step that required an excluded local patch. |
| Uncommitted expansion | Recording album lookup and tests were ported separately. The remaining captured edit set needs review. |

## Before promotion

1. Compare the latest local worktrees on both machines against the captures. Preserve staged, unstaged and untracked work independently. Keep the original expansion folder intact. Recheck excluded files locally. Never feed a capture containing mass deletions into a merge.
2. Review personal video seeking, recovery, local matching, playback handoff and paired controls as separate changes with regression tests. Check the CLI batch in `integrate/video-pan`, the audio checkpoint and the two playback QA branches against current behavior. Treat older installation scripts, repository dumps and dependency proposals as individual reviews.
3. Run the repository CI matrix, Python coverage, web and Electron checks, dependency audits and the Decks Windows build. Exercise paired sharing with library access on and off. Check audio transitions, downloads, captions, seek, lyrics, waveform, command recall and Pulse on Windows. Confirm both PCs report the same expected commit and a clean central checkout.
4. Set required checks and protect the target against force pushes and deletion. Change the GitHub default only after reviewing the outstanding items. Retarget active PRs deliberately. Keep the old branches through acceptance.

## Normal development

Use an independent checkout of `dev-7` on each PC. Fetch first, advance only by fast-forward and branch short-lived changes from the updated target. Push the feature branch by name and open a PR against `dev-7`. After it merges, refresh both checkouts. Installed dependencies, music, account grants, caches and local preferences remain device-specific.
