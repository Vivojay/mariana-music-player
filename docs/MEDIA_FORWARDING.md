# Media forwarding

Create names for stream requests in the active native listener profile. The terminal, full-screen TUI and Electron terminal use the same graph. An approved local browser session can send native commands to that same host. The standalone browser player supports the same commands in its own device and listener profile. Open **Library → Media forwarding rules** in Flow for the graph. Phones using this player share its behavior. Watch remotes require their own control integration.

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

The native command opens an offline HTML snapshot in your default browser. Run it again after editing rules. In the standalone player, the same command opens Flow → Library → Media forwarding rules. The panel updates when rules change. Both views include a text listing and support scrolling through large graphs.

Names begin with an ASCII letter and support letters, digits, hyphens and underscores, up to 48 characters. They are case-insensitive. Forwarding continues through nodes with outgoing edges even if those nodes have bindings. A shortest path uses the fewest edges. Equal-length paths are compared alphabetically by the sequence of normalized names. A bound destination that fails at playback time reports a playback error; the graph does not silently switch recordings. Graphs support up to 256 names and 1024 edges. Edits affect subsequent named requests. Ordinary track numbers, URLs, queues, and recorded sessions retain their existing identities.


In the standalone player, bind the number from `library list` to keep a reference to an imported file on this device. The browser also accepts canonical HTTPS media file URLs from Internet Archive downloads and Wikimedia Commons uploads. For example, use `forward bind interview https://archive.org/download/ITEM/episode.mp3` with a real public item and filename. These destinations use the browser player and its supported codecs. Native YouTube bindings use the native extractor. Browser edits use Web Locks on a secure origin and are retained in the active browser profile. Use `forward viewgraph START` or enter the starting name in Flow to see the marked path. A missing stored file must be imported and bound again.
