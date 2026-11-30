# Named listening workspaces

A named workspace keeps a listener's playlists, favorites, queue, settings, library index and locally recorded session data together across launches. Use one for a long-running station, rehearsal or shared listening session.

```shell
python main.py --workspace "Friday Set"
python main.py --tui --workspace "Friday Set"
python main.py --list-workspaces
python main.py --profile "Studio" --workspace "Friday Set"
python main.py --profile "Studio" --list-workspaces
```

The first launch with a name creates an empty workspace. Reopen it with the same listener and name, even with different letter casing. Use the original listener name with `--profile` if your selected listener has changed. A listener rename preserves its workspaces. A launch without a workspace opens the listener's ordinary data. Embedded and packaged native launchers that start the same backend can supply the same name through `MARIANA_WORKSPACE`. The explicit command-line name takes precedence.

Each workspace has its own SQLite database, configuration, library roots, statistics, locally recorded activity, keychain namespace and temporary files. Add media roots through normal setup. Referenced audio files can stay in their original directories. Workspace names identify local data within the operating-system account. The account's filesystem permissions protect it. Manage listener profiles outside a workspace. Inside it, `profile current` identifies the active workspace.

Run `web session` from the workspace to pair Console or Flow to its collections and playback. After quitting and reopening Mariana, run `web session` again and use the new invitation. The new host starts with fresh browser grants and sharing choices. Saved playlists and ratings are available after reauthorization. Standalone browser or mobile storage, old browser command transcripts, and media on another computer require their own migration or synchronization.
