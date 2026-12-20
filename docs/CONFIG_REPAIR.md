# Windows settings, command recall and completion checks

## What changed

| Windows failure | Expected behavior and regression checks |
| --- | --- |
| Session history | The default profile remembers approved commands. The memory-only test now uses an isolated temporary SQLite file, selects `recall off` through the history API and reopens the same file. A second test verifies default recall of `media video-cache status` while keeping a plain search and arbitrary trailing text out of the saved profile. |
| Native action coverage | The native grammar now declares the `media video-cache` parent used by the dispatcher. Completion offers `status` before `clear`. Both child paths were already present. The portable player has no such route. |
| Additive settings merge | The property test now uses repeatable generated inputs, common keys to force collisions, and explicit Unicode examples. It retains the input, output and change-flag checks and requires a second merge to return the same settings with no changes. Additional cases check that nested arrays are independent of their inputs. |

Repeating an older command now moves it to the newest position while preserving the other entries in a full 100-command session. A lock protects the in-memory history during updates and reads.

Settings migration continues to accept blank YAML documents. It now rejects roots such as `false`, `0` and `[]` before any write. A migration test verifies that a second load performs no save.

## Verification still needed on Windows

The earlier Windows report contained failing test names without exception details. The original merge property passed on Linux. The revised generator avoids first-use Unicode category indexing and keeps the usual Hypothesis health checks. The exact cause of the Windows failure remains open until a run with the pinned dependencies on Windows.

The full verification helper covers these tests through the complete Python suite. For a separate repeatability check, activate the project's Python environment and change to the recovered Studio checkout. The following runs use the same temporary profile, isolated from the user's saved settings.

```powershell
$previousData = $env:MARIANA_DATA_DIR
try {
    $env:MARIANA_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
    1..2 | ForEach-Object {
        python -B -m pytest -q --tb=short tests/test_config_edges.py tests/test_config_manager.py tests/test_command_completion.py tests/test_terminal_command_history.py tests/test_native_grammar_coverage.py
        if ($LASTEXITCODE -ne 0) { throw 'Keep the first failing test and exception type for review.' }
    }
} finally {
    $env:MARIANA_DATA_DIR = $previousData
}
```

For manual confirmation, type `media video-cache ` and press Tab in the native terminal. Select `status` and press Enter to inspect cache usage. Running `clear` releases cached picture data. Switching a real profile to `recall off` deletes its saved command history, so use the temporary test profile for that check.
