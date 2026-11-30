# Native media forwarding

Name an indexed recording or a YouTube video in the active listener profile. The CLI, full-screen TUI, and Electron terminal use the same saved routes.

```text
forward bind acoustic 19
forward bind live https://www.youtube.com/watch?v=abcdefghijk
forward add evening concert
forward add concert live
forward add evening acoustic
forward resolve evening
forward viewgraph evening
forward viewgraph evening --visual
play @evening
```

In this example, `evening -> acoustic` takes one hop. The route through `concert` takes two. Resolving or inspecting a graph makes no provider requests. Playback prints the chosen path and its destination before opening the recording. Normal playback checks still apply if an indexed file is missing, blocked, or unavailable from the provider.

| Command | Behavior |
| --- | --- |
| `forward bind NAME LIBRARY_NUMBER` | Bind a name to the stable identity of an indexed file. A change in library numbering leaves the binding intact. |
| `forward bind NAME YOUTUBE_URL` | Store the recording ID. Playback constructs the canonical YouTube watch link. |
| `forward add A B`, `forward remove A B` | Insert or remove a directed edge. Adding the same edge twice is idempotent. Every successful edit is atomic. A cycle, including a self-loop, is rejected. |
| `forward unbind NAME` | Remove a destination binding while retaining its incoming and outgoing rules. |
| `forward resolve NAME` | Show the shortest route to a bound terminal node. An unbound dead end is ignored. |
| `forward viewgraph [NAME]` | List directed edges and terminal bindings. Supply a start name to mark the selected edges with an asterisk. |
| `forward viewgraph [NAME] --visual` | Show the graph as a diagram. Arrows point toward the destination. The selected route has thicker green arrows and outlined nodes. |
| `forward play NAME` or `play @NAME` | Open the selected destination with the host's existing player. |

The native command opens an offline HTML snapshot in your default browser. Run it again after editing rules.
