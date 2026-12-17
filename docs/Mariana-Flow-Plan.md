# Mariana Flow · Artwork and playback

The cover is the way into a larger view of the recording. Closing the artwork returns to the same tab and playback position. The artwork view never starts another audio stream.

## What carries over from the six pages

| Pages | Design choice | Behavior in Mariana |
| --- | --- | --- |
| 1–2 | Framed sleeve, prominent title, play control crossing the lower strip | Center the title between equal navigation areas. Put the timeline beneath them. Give controls enough contrast against bright covers. |
| 3 | Photography, album context, artist credits and neighboring covers | Start with the recording’s own art as a backdrop. Show the whole image in the foreground. Use a separate artist photo only when the identity and image source are known. |
| 4 | Track numbers and progress | Use queue position. Two copies of the same song can have different neighbors. |
| 5–6 | Blur, layered credits, grouped counts and an engagement curve | Distinguish personal plays and listening time from public statistics. Keep chapter boundaries, liked ranges and deliberate seek peaks legible together. |

## Iteration 1 · Included in this update

- Click the cover in the dock or Flow, or enter `thumb show` in Electron. Click the cover again for a larger uncropped view. Escape closes the viewer. A new recording clears the previous image.
- `thumb status` reports availability. `thumb show --fetch` requests supported provider artwork once. `thumb enable` and `thumb disable` control automatic online retrieval.
- A paired browser needs library sharing for current artwork. The standalone browser reads supported embedded ID3v2.3, ID3v2.4 and FLAC pictures from the first 8 MiB of a local file. A recording without artwork can remain unillustrated.
- In **Chapters**, hearts save likes. Checkboxes choose snap targets. A red stripe spans each liked chapter. Use `chapters like` for the current chapter, `chapters like 5` for a particular one, `chapters unlike 5` to remove the mark and `chapters liked` to list saved chapters on this recording.
- The Python host saves likes by recording and start time. A paired session uses that host. A standalone browser stores likes under its current profile. Moving chapter start times during a later edit can change which marks match.
- `lyrics` and `lyr` open the player lyrics display. A chaptered YouTube album uses the current song and a chapter-relative clock. A matching result depends on metadata and provider coverage. `lyrics status`, `lyrics current --refresh` and `lyrics hide` remain available.

## Iteration 2 · Put the queue around the cover

Expose previous and next queue entries with safe display titles, up to three credited artists and cache references for available images. Keep visible arrows if there is no artwork. Under 600 pixels, show compact arrows and reveal details on focus or press. Predict neighbors only where the active queue strategy supports it. Keep full-screen video and artwork separate.

Verify shuffle, repeat-one, duplicates, a single-item queue, missing pictures, keyboard navigation and a remote queue change during a pending image request.

## Iteration 3 · Add context without covering the photograph

Connect album and playlist labels to their actual sources. Let the user expand a credit to see its role and provenance. Where a permitted artist photo exists, add it to the backdrop with a readable gradient. Keep the sleeve sharp. Let a long title travel within its own bounds and honor reduced motion. Use the same sizing, focus treatment and type scale in the media workspace, Flow cards and dialogs.

Verify mixed scripts, right-to-left titles, text scaling at 200%, portrait and landscape artwork, light and dark themes, and slow or failed image loads.

## Iteration 4 · Bring listening history into the expanded view

Bring the existing seek envelope and precision preview into the expanded timeline. Show actual listening time and personal streams alongside the album when available. Name the metric and its source. Keep private listening history off unshared screens. Only display public play counts or listener groups when a provider supplies them and sharing permits it.

Verify hovering, dragging, touch, keyboard seeks, snapping, paused playback, live radio, a new stream with no history and deliberate seeks across chapters.

## Release check for each iteration

Run the same sequence in Electron, a paired Python session and a standalone browser. Check the mini-player too. Start with no artwork, load a local cover, switch to a chaptered stream, like a chapter, drag across a boundary, close the viewer and restart. Confirm that the correct likes persist, a late lyric or cover cannot replace the current result, and the original tab and queue are intact.
