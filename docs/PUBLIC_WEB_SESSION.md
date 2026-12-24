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
| `organize` | Create, rename and append to playlists, save racks with Studio, and change discovery schedules. Include `library`. |
| `online` | Use YouTube search with playback or queue permission. With `organize` also change Home discovery consent. Include `library`. |
| `all` | All of the above. Reserve this for your own trusted devices. |

Both views enforce the same device grants. Console can submit permitted player commands such as `p`, `.next`, `seek +10s`, `volume 40`, `play 42`, `video open` and `fx status`. Some shared menus show commands that require other rights or the host. Unknown commands, arbitrary paths and URLs, account sign-in, microphone activation, installations, host administration and persistent paired command recall are unavailable remotely. Shared player, queue, discovery selection and effect changes affect everyone. Audio plays on the host. Use `live start` separately for listening.

Use `web to 1 view console`, `web to 1 notice Hello` or `web to 1 services deny meters` to address one browser. `web help` lists the controls.

Invitations last 10 minutes and may be used by multiple devices. `web invite` rotates the link and cancels unapproved requests. Requests expire after three minutes. The session lasts up to four hours, and inactive tabs expire after 90 seconds without contact. If a phone sleeps or you reload the page, open a valid invitation and pair again. There are at most 16 devices including up to 8 pending requests. Relay availability and latency vary.

## Control the host from Flow or Console

On your own phone, open the exact link from `web session --public`. After confirming its six-digit code on PC1 with `web approve CODE all`, use either view. To replace the rights on an existing connection, run `web devices`, then `web permissions 1 all` using the actual device number. The tab reloads with the replacement rights. For a smaller grant use `web approve CODE transport library queue`. Add `favorites` for Like and ratings, `studio` for effects or `console` to see command output.

- Tap **Lyrics** during playback. The panel requests the current recording once, follows track changes, and offers available versions and a refresh button. Closing it closes this tab's view. The same host resolver handles `lyrics current`, `lyrics search TITLE --artist ARTIST`, `lyrics pick 1`, `lyrics offset +100` and `lyrics hide`. A provider may have no match. Explicit lookups may send title and artist to the configured provider.
- Enter `/ys "@yeatmusical" 15` to play or `queue ys "Daft Punk" 5` to append. Choose a row in this browser. A single result goes straight to the requested action. A result list belongs to one tab and action, expires in five minutes and can be used once. Starting another multi-result search replaces it.
- Use `playlist create "Road trip"`, then `playlist add "Road trip" media 4 7`. Use current library numbers. Rename with `playlist rename "Road trip" "Drive"`. Delete and clear stay on the host.
- Try `home search language:de`, `home details wfmu` or `artist search Daft Punk` from Console. Artist search needs online access.
- Control host EQ with `eq band 1000 -2`, `eq deesser gentle` or `eq preset apply "My mix"`. Saving a preset also needs organize access. Host EQ affects the speakers. The shared FX rack can also reach the room.
- Use **Studio** to edit the shared FX rack. Run `fx preset wide-stereo`, `fx add level-trim`, `fx save travel`, `fx load travel`. Deck controls require a running bridge. Have the host perform initial Mixxx setup.
- Open **Commands** for schedule and mix shortcuts. A draft can be edited before submission. Use `recall off` to stop remembering new commands in this public tab. `recall clear` clears tab history. Private terminal history stays on the host.

An anonymous Live Room has no controller actions. Use `live start --info Evening` at the host for a read-only progress panel and adjacent queue entries. The host controls whether these details are shared and whether listeners hear the rack. The public session and the room have different invitations.

### When the connection drops

Flow and Console pause controls while retrying a lost status request twice, after 0.5 and 1 second. An online event can bring the next attempt forward. The browser discards old video frames and captions and requests fresh state. A failed write is never automatically repeated. Check the host state before retrying a write yourself. A denial or revocation ends the session immediately. After an extended outage ask the host for `web invite`.
