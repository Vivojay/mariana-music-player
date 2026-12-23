# Use the web player from another device

Start Mariana on the host. Use `web session --public` for Flow or `web session console --public` to start in Console. Both views use the native companion and can switch at any time. Plain `web session` and `web session flow` stay on this computer. Local trust flags cannot be combined with public access.

The host needs the open-source Tunnelmole client (`tmole` on PATH). Guests use a browser without an app or account. The hosted relay can see and modify HTTPS traffic, including tokens, library data and controls. Only use this with a relay and devices you trust. This is not end-to-end encrypted. Keep the exact invitation private, including the part after the hash.

1. Open the invitation on the other device. Enter a short device name and tap **Request access**.
2. Check the six-digit code on that screen. Type `web approve 123456 all` on the host with the actual code for your own device. For guests, choose a smaller set of rights. Device names are just labels.
3. Type `web devices` to list IDs. Use `web permissions 1 transport` to replace the rights for device 1. Its page refreshes with a new session, discarding private panels, pending commands, unsent text and video. Commands already executing can finish.
4. Use `web revoke 1` to disconnect one device. `web revoke all` disconnects every tab and invalidates the invitation. `web close` shuts down the tunnel. The player stays open.

## Choose access

Each approval starts with current playback information. Use `view` alone for read-only access. Combine rights with spaces. For example, `web approve 123456 transport library queue` permits browsing, playback and queue edits. Each browser tab needs separate approval.

| Right | Allows |
| --- | --- |
| `transport` | Shorthand for `playback seek skip volume` |
| `playback` | Play and pause. Add library to choose a recording, and queue for queue replacement or jumps. |
| `seek` | Seek, speed and replay |
| `skip` | Previous and next |
| `volume` | Player volume and mute on the host |
| `library` | Home, history, artwork, collections, similar tracks, Explore and lyrics |
| `queue` | Change queue order, repeat and entries. Adding indexed recordings also needs library access. |
| `favorites` | Likes, ratings and chapter preferences |
| `video` | Controller picture and captions. Include `library`. |
| `studio` | Studio views and supported FX, Pulse and deck controls. Include `library`. |
| `clips` | Capture frames and clips into the host's clips folder and change shared clip marks. Include `library`. |
| `console` | Additional player queries and printed output from allowed commands. This may include private media information. |
| `all` | All of the above. Reserve this for your own trusted devices. |

Both views enforce the same device grants. Console can submit permitted player commands such as `p`, `.next`, `seek +10s`, `volume 40`, `play 42`, `video open` and `fx status`. Some shared menus show commands that require other rights or the host. Unknown commands, arbitrary paths and URLs, account sign-in, microphone activation, installations, host administration and persistent paired command recall are unavailable remotely. Shared player, queue, discovery selection and effect changes affect everyone. Audio plays on the host. Use `live start` separately for listening.

Use `web to 1 view console`, `web to 1 notice Hello` or `web to 1 services deny meters` to address one browser. `web help` lists the controls.

Invitations last 10 minutes and may be used by multiple devices. `web invite` rotates the link and cancels unapproved requests. Requests expire after three minutes. The session lasts up to four hours, and inactive tabs expire after 90 seconds without contact. If a phone sleeps or you reload the page, open a valid invitation and pair again. There are at most 16 devices including up to 8 pending requests. Relay availability and latency vary.
