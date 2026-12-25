# Search, recurring mixes and scripting

## Find a song

The number on the left is the library index. In a playlist or queue it is the original position. Sorting changes which row comes first without renumbering anything. The preview, list, result navigation and numbered play commands use the same order.

| Command | Result |
| --- | --- |
| `f simar` | Ascending index, with the existing typo-tolerant matcher |
| `f simar --desc` | Highest index first |
| `f simar --sort title --asc` | Alphabetical by title, falling back to filename |
| `f simar --sort rating --order desc 5` | Five highest-rated matches |
| `f simar --sort relevance` | Strongest text matches first, then plays and recommendations |
| `.f2 simar --sort plays --desc` | Play the second result in that order |
| `find --in queue simar --sort artist` | Queue matches by artist |
| `f simar --exact` | Turn off fuzzy matches |

Use `--sort index|title|artist|album|plays|rating|favorite|size|relevance`. Use one of `--asc`, `--desc`, `--order asc` or `--order desc`. The default direction is ascending except for relevance. Library-only fields are plays, rating, favorite and size in bytes. Tied field values use ascending index. Missing text sorts last. Allow up to 15 seconds for recent play or rating changes to reach the interactive cache. Relevance needs ranked matching. Use `--fuzzy` for it in other collections. The bundled programme catalogue has its own provider order. Raw find keeps trailing numbers as terms.

### After a library scan

A completed background scan becomes visible when you submit a library search, open the library list, or run `count` or `library status`. The numbered library and the default library queue follow the same ordered recordings. A custom queue, album or playlist keeps its own order. The current recording remains selected if it still exists.

A new listing can change numbers when tracks have been added, renamed or removed. Use the number in the latest listing. Typing a number alone does not refresh the list behind your selection. During a scan, the previous list stays available. If the counts differ, let the scan finish and run `library status` again. No queue reset is needed.

## Refresh discovery

Run `schedule on` once in Mariana. Use `schedule status` for results and `schedule off` to stop future runs. The setting belongs to the current listener and workspace. The host checks once per minute while open, including after sleep or a missed run. Jobs catch up once per current period. An in-progress job may finish. No OS service is installed. Scheduling starts disabled.

| Job | Computer's local time | Action and access |
| --- | --- | --- |
| Daily | 06:00 | Rank a pool favoring recent starts and ratings with the existing recommender. `recommend daily` lists up to 15 local picks. |
| Weekly | Monday 06:00 | Prioritize less-played tracks over 30 days and rank for diversity. `recommend weekly` lists up to 30. |
| Trending | Top of each hour | `recommend trending` ranks up to 20 local tracks by starts during the previous 24 hours. This is personal listening data. |
| Home | Midnight, 06:00, noon and 18:00 | Ask the existing Home service to refresh only if online discovery is enabled. Check `home status` for provider results. |

Use `schedule run` to run all now or `schedule run daily` to refresh one. The other job names are `weekly`, `trending` and `home`. Manual runs work while the timer is off. A saved mix keeps stable track identities. Deleted, unavailable and blocked tracks are filtered on display. Play the displayed library number with `play NUMBER`. No automatic queue edits, playback or recommendation impressions occur. A closed player does no background work. Use a one-shot CLI job for an external scheduler.

## Use PowerShell outside the player

From the source folder with the project environment activated, try the following.

```powershell
python -m mariana f simar --sort title
python -m mariana --json f simar --sort rating --desc 5
python -m mariana complete 'f simar --sort '
python -m mariana --json complete --history 'f ima'
python -m mariana --json commands queue
python -m mariana schedule status
python -m mariana schedule run weekly
python -m mariana recommend weekly
python -m mariana --line 'find --in playlist "Road trip" simar'
```

Put global options before the command. Use `--profile NAME` and `--workspace NAME` to select existing data. Initialize the profile in the player first. Direct library find uses a read-only SQLite snapshot of the indexed library. Other native commands can load profile services. Avoid concurrent edits to the same profile.

Ordinary `complete` returns syntax suggestions. Use `complete --history` on your own machine to include [repeated music searches](COMMAND_COMPLETION.md#repeated-music-searches) saved with `recall searches`. The local Python equivalent is `api.complete("f ima", history=True)`. Both read the selected profile and workspace without adding a search or changing the saving preference. Focus mode blocks this history lookup. Avoid sharing its output in public logs.

`--json` returns `ok`, `output`, `data` and `error`. Search and saved mixes include structured rows. Other native operations can return text only. Exit 2 indicates a rejected or failed one-shot request. Some legacy commands print warnings without a structured failure. The `commands` catalogue includes interactive syntax too. JSON includes permitted head-level operations under `standalone` and `session_extra`. Null means unavailable in that group. An empty string permits the bare head. An asterisk passes operands to the native parser.

## Python API and JSON lines

```python
from mariana import api

print(api.search("f simar --sort title"))
print(api.complete("schedule r"))
print(api.execute("schedule status"))
with api.Client() as player:
    print(player.execute("fx preset wide-stereo"))
    print(player.execute("fx add level-trim"))
    print(player.execute("fx status"))
```

`python -m mariana --stdio` reads one JSON object per line, for example `{"command":"queue list"}`. Keep stdin open for a sequence. Each client owns an independent player process, audio and rack. It shares the selected profile's saved data. Closing the pipe ends that process. Use one writer per client. No network API or authentication listener is created. Use a trusted caller. Never accept raw commands from a public webpage.

Session commands include playback, queue changes, seeking, speaker volume, local room previews and rack changes. Use the interactive terminal for installs, account setup, public links, device approvals and any confirmation. A one-shot invocation can run an individual local mix job. Provider refreshes need the running host. To control an existing player from a phone see [public web sessions](PUBLIC_WEB_SESSION.md). For read-only listening see [Live Rooms](LIVE_AND_DISCOVERY.md).

## Run a sequence from PowerShell

Run the following from the project directory after closing any other process editing this profile.

```powershell
@(
    'count'
    'f simar'
    'f simar --sort rating --desc 5'
    'schedule status'
    'recommend daily'
) | .\.venv\Scripts\python.exe -m mariana --batch --json
```

Each nonblank input line is one command in a single private player. JSON mode includes the input line number. A reported failure ends the batch with exit 2. Earlier commands remain applied. The JSON lines worker also supports `Client.execute_many(["count", "schedule status"])`. Use `stop_on_error=False` to keep processing after a failed result. Interactive confirmations and account operations stay in the host. Run `python -m mariana --json commands` to see the available command families.
