# Listener and artist XP

In **Listening XP**, sort **Artist scores** by **Longest average play**. The displayed seconds per play use the selected window’s credited seconds divided by its positive play count. Rows missing a play count sort last. This local view never changes XP, publishes a profile, or combines overlapping artist credits into listener time.

**Artist plays and collaborations** · The profile, CLI artist table and Flow use the same ledger windows. One play with two distinct credited artists adds one profile play and one play to each artist. A duplicate artist ID within that play adds no credit. Multiple artists with the same label and different IDs remain distinct. **Most plays** and **Collaborations** sort or filter the displayed top 50. One XP remains one whole minute of decoded playback. Existing cumulative exports and explicit play sync keep their wire formats and consent rules. Deployment across real users remains open. [Validation](TESTING.md).

When there are more than 50 artists, both `streams artists` and Flow show the display limit and total number identified in the selected period. Search covers the displayed leaders. The ranking limit never truncates the artist export or the profile score.

Use **Local only** to see artists without a shared identity. The current search and sort order follow listening-period changes within the same Studio desk. Searching stays local and does not trigger a sync or change scoring.

The `streams xp` and `streams artists` commands now show collaboration hours and plays when present. The profile line already includes that time. Recent periods use the same accounting.

## Collaborations

The listening panel shows collaboration plays and time for the last 24 hours, seven days, 30 days and lifetime where available. These are a subset of the listener total. A 15-minute play with two distinct credited MusicBrainz artist IDs contributes 15 minutes to the listener and 15 minutes to each artist. Repeated IDs count once. The controller receives `collaborationPlays` and `collaborationSeconds`. Publishing to the shared artist service stays opt-in. Verify real multi-profile totals, retries and withdrawal before calling global XP live.

**Listening XP** separates plays with a known artist ID from plays without one. The latter still earn listener XP and can show a local name. Shared artist credit requires an ID. Time is summed independently before conversion to whole seconds. The displayed categories can differ from the overall total by one second. Multiple credited collaborators receive the same duration while the profile counts the play once.

## Earning and sharing

### Listen by period

In **Listening XP**, switch between Lifetime, Last 24 hours, Last 7 days and Last 30 days. Use `streams xp 1d`, `streams artists 1d`, `streams xp 7d`, `streams xp 30d`, `streams artists 7d` or `streams artists 30d` at the terminal. Plain commands show lifetime scores. A single local database query groups play starts into rolling 24-hour periods. The lower boundary is inclusive. A play started before the window is excluded, even when its ending is newer. Future timestamps are excluded from recent periods. The ledger has a start time and cumulative decoded frames per play, so it cannot allocate exact listening seconds across midnight.

Every valid collaborator receives the play once, independent of duplicate metadata. The listener receives it once overall. Fractions carry across plays before XP is rounded down. Switching views sends nothing to the artist service. Shared snapshots and sync preview use the full history.

A profile earns one XP per completed minute of decoded playback. An hour gives the listener 60 XP and each distinct credited artist 60 XP. A 45-second listen and a 15-second listen count together. Seeking forward adds no listening time. Play counts alone earn nothing. Aggregate uploads use whole seconds. Optional play sync preserves the exact decoded output frame count at 48 kHz, including fractions across plays.

Use `streams xp` for this profile and `streams artists` for up to 50 local artists. The calculation includes all distinct MusicBrainz artist IDs in the recording credit, even beyond the first 16 names. Duplicate IDs count once per recording. A recording without identified credits still earns listener XP. Its library artist name can appear locally. Name-only artist credits remain private.

See [Studio setup](STUDIO_PREVIEW.md#6-listening-xp) for host and private service configuration. Use a dedicated contributor token per independent profile. The optional ledger adds each contributor's seconds for an artist before awarding XP. Two contributors listening for 30 seconds each yield one shared artist XP. A single listener who plays two credited artists together earns one minute of profile time for that minute of playback.

## Mirrored histories and token rotation

Flow's Listening XP panel filters the top 50 local scores by name or identified artist. Sort by time, name or seconds to the next XP. The panel shows how many plays have identified artist credits and the corresponding hours. A duet counts once in this figure. Plays with no decoded frames are excluded. Host and paired Flow warn if this session lost counters. Changing the filter stays local.

The service reads a comma-separated list in `MARIANA_XP_KEYS`. A bare 64-character lowercase SHA-256 token digest still selects the contributor identified by its first 32 characters. The optional form `digest=owner` binds a credential to a 32-character lowercase hexadecimal contributor ID on the server. Use a random, unique owner ID for each new independent profile. The client cannot supply this field. Invalid entries, repeated digests and invalid privacy thresholds stop service with HTTP 503.

1. For a second device mirroring the same counters, add its token digest mapped to the existing owner's ID. Both credentials now share one per-artist maximum in merge mode. A 100-second copy followed by a 90-second copy still counts as 100 seconds.
2. For a rotation, add the new credential with the original owner ID and remove the old credential. Reload the service environment. The old key must receive HTTP 403. A credential for an owner can also withdraw **all** that owner's shared seconds. Give it only to that same account.
3. Keep one authoritative writer for replacement. A mirror with stale counters could overwrite newer data after requesting a fresh revision. The revision check guards simultaneous writes. It cannot distinguish a fresh counter from a stale one. Mapping a credential to another owner leaves earlier records in the original namespace. Withdraw or migrate those before remapping an existing contributor.
4. Set `MARIANA_XP_MIN_PROFILES` to a whole number from 1 through 999999. The default is 1 for compatibility. At 2, for example, one person's mirrored tokens count once. The service excludes a track's artist from rankings until two distinct contributors share credits. Direct artist lookup returns the same zero as an unknown artist below that threshold.

## Sharing independent device histories

For a user with independent offline listening sessions, the optional v3 ledger aggregates plays under one server-assigned owner. Two devices that play different recordings for 30 seconds each earn that profile one XP. If both recordings credit the same artist, the artist also receives one XP. A mirrored copy of either play contributes no extra credit. The same song played again has a fresh playback occurrence and earns new time.

**Choose a sharing mode per profile.** The existing `streams share-xp confirm` sends only artist totals. Play sync shares more detail. It is off by default, requires an explicit server setting and uses separate host commands. Do not enroll an existing aggregate contributor until you have checked the migration steps below.

1. Set up the private HTTPS service described in [Studio setup](STUDIO_PREVIEW.md#6-listening-xp). In `MARIANA_XP_KEYS`, bind a separate credential digest per device to the same contributor ID for that person. Keep profiles for different people separate.
2. On the server, list exactly the permitted 32-character lowercase hexadecimal owner IDs in `MARIANA_XP_PLAY_OWNERS`, separated by commas. An empty value leaves play sync off. Restart the service after changing its environment. This list grants no access without a valid mapped bearer. Each host keeps its own `MARIANA_XP_TOKEN` and trusted `MARIANA_XP_ORIGIN` private.
3. Run `streams preview-plays` locally or click **Preview play sync locally** in the host Listening XP panel. The preview reports the count, estimated request bytes and fields without contacting a service. It operates on current data. New listening can change the next upload. A preview or sync stops if the current process lost counters or a single occurrence has ambiguous local identities.
4. From the standalone terminal on each participating host, run `streams share-plays confirm` only when you intend to send this profile's complete timed history. The command obtains a revision, then submits batches. There is no background sync. Sharing and remote profile reads are unavailable from paired sessions.
5. Use `streams shared-xp` on a configured host to read the owner's combined play count, hours and XP. The local `streams xp` score stays local. Use `streams global ARTIST-UUID` or `streams leaders` to see artist aggregates subject to the audience threshold. All credentials for the same owner count as one contributor.

**Privacy.** A batch contains stable opaque identifiers derived from random playback occurrences, decoded output frame counts and zero or more distinct MusicBrainz artist IDs. The host sorts by the derived identifiers. No file paths, media identifiers, raw playback IDs, user names, timestamps, track titles or artist names are sent. Even an unidentified recording contributes a play and its duration to the listener. IDs can link repeated uploads. Durations and artist credits may reveal listening habits. The service retains play rows until withdrawal, so restrict database and backup access.

**Merging.** Each owner and play ID has one maximum duration. A shorter copy cannot subtract time. The profile receives time once. Each credited artist receives that same duration. Unidentified plays can gain identified credits later, including their previous listening time. A stale client with no artist IDs cannot erase existing credits. A conflicting nonempty artist list blocks the entire affected batch. Artist totals enter the shared rankings in whole seconds per owner after accumulation. Independent simultaneous plays with different IDs count separately. Imported histories that regenerate occurrence IDs cannot be deduplicated reliably.

**Migration and withdrawal.** Existing aggregate snapshots have no play IDs. The service rejects combining them with play sync under the same owner. If no complete local history survives, keep the older aggregate mode. To migrate, first check all device histories, save private backups, stop other writers and explicitly withdraw the old contribution with `streams withdraw-xp confirm`. Enable play sync and intentionally share each device's history. For a subsequent artist correction, reconcile metadata on all copies before withdrawing and resubmitting. Withdrawal removes all shared plays, durations, artist credits and revisions for this owner in one transaction. It leaves local history and other owners intact. Revoke all of this owner's credentials at the service to prevent future resubmission. To revert to aggregate mode, withdraw the plays, remove the server opt-in and use one authoritative aggregate writer.

## Play sync HTTP contract

These endpoints belong to the separate artist service. They require the configured owner bearer over HTTPS and the server opt-in. The paired controller token does not grant access.

| Request | Input | Successful result |
| --- | --- | --- |
| `POST /v3/plays/revision` | Empty body before reading local data | HTTP 204 and a strong ETag scoped to this owner |
| `PUT /v3/plays` | JSON batch with `If-Match` set to the previous ETag | HTTP 204 and the next ETag after committing this batch |
| `GET /v3/profile` | Empty body | JSON with integer `version` 3, `plays` and whole `seconds` for the authenticated owner |
| `DELETE /v1/credits` | Empty body | HTTP 204 after clearing the entire owner contribution, including plays |

Each JSON upload contains exactly `version` 3 and `plays`, an array of 1 to 1,000 unique plays. A play contains exactly `id` (32 lowercase hex characters), `frames` (positive integer number of decoded 48 kHz output frames) and `artists` (up to 256 unique canonical MusicBrainz UUIDs). Each request is bounded to 2,000,000 bytes. Both one play and the owner's total must stay below 2³² seconds. Unknown fields, duplicate keys and malformed data fail with HTTP 400. The host does not send a profile ID. No query strings, redirects or transfer encoding are used.

A disabled owner receives HTTP 403. Existing aggregate contributions or conflicting credits produce 409. Missing or malformed preconditions produce 428. Concurrent uploads and withdrawal invalidate an earlier ETag with 412. Failed batches roll back, including the revision. Earlier successful batches remain committed. After an interruption inspect `streams shared-xp`, then repeat the explicit upload if appropriate. Replaying the same plays is safe. No stale retry, automatic correction or legacy upload fallback runs.

## Checking shared rankings

Use `streams leaders` at a standalone host terminal with the private artist service configured. This requests up to 20 artists by aggregate listening time. The service breaks ties by canonical artist ID. The client calculates XP from seconds, matches names against local MusicBrainz identities and displays an ID for an unfamiliar artist. Names and individual contributor totals stay out of the response. An empty result means no shared artist has time yet. Requests are explicit, bounded and reject redirects. Flow displays local progress to the next point even when the private service is unavailable.

## Correcting a credit on a private instance

The default `MARIANA_XP_SYNC=merge` keeps the highest reported whole seconds for each contributor and artist. This makes repeated sharing safe. A corrected track attribution can leave the former artist's high-water mark in place. To replace this profile's prior contribution after a correction, use the following procedure.

1. Verify the active profile and its local totals. Review `streams export-xp` privately for the complete list of identified artist IDs and seconds. Any artist omitted from a replacement loses this profile's previous contribution. Check that the token is unique to this profile and the local history is complete.
2. For this launch only, set `MARIANA_XP_SYNC=replace` in the host environment. Start Mariana, then run `streams share-xp confirm` from the standalone host terminal. Changing the setting alone sends nothing. This replaces all shared artist credits for the token in one transaction. Other contributors keep their credits.
3. Verify corrected artists with `streams global ARTIST-UUID`. Return the environment to its previous value after exiting. An empty snapshot is rejected. To remove every shared credit under the token use `streams withdraw-xp confirm`. Local listening stays intact.

The client refuses a replacement if the current session has dropped listening counters. Earlier gaps, missing identities, incomplete migrations or a stale local database may still change the result. Use merge for ordinary updates. If a request fails after submission, check the shared totals before retrying.

## Aggregate snapshot HTTP contract

The service uses the existing contributor bearer over HTTPS. Only the configured host can initiate sharing from Mariana. Both write modes accept a JSON object containing integer `version` 1 and an `artists` map keyed by canonical MusicBrainz UUIDs with positive integer seconds below 2³². The maximum body is 2,000,000 bytes. The server assigns the contributor from the bearer. It rejects client-supplied profile keys.

| Request | Behavior |
| --- | --- |
| `POST /v1/credits` | Merge by maximum and invalidate this contributor's pending replacement. |
| `POST /v2/credits/revision` | Empty body. Returns 204 with a strong ETag scoped to this contributor. Request it before reading local totals. |
| `PUT /v2/credits` | Supply that ETag in `If-Match` and a complete nonempty snapshot. Success returns 204 and consumes the revision. |
| `DELETE /v1/credits` | Empty body. Remove the authenticated contributor's totals and pending revision. |
| `GET /v2/artists` | No body or query. Returns version 2 and up to 20 artist IDs with seconds. |
| `GET /v1/artists/{uuid}` | Read aggregate seconds and XP for that artist. |

An absent or malformed precondition returns 428. A used, withdrawn or superseded revision returns 412. Invalid snapshots return 400. A database failure returns 503 and rolls back the replacement. The client never retries a stale replacement automatically or silently switches to merge. Legacy v1 posts can still add credit after withdrawal. A new explicitly authorized share can also restore historical totals. Stop pending legacy uploads and revoke the credential at the service when permanently retiring a contributor.

## Verification and open work

Run `python -m pytest -q tests/test_xp_sync.py tests/test_xp_plays.py tests/test_stream_engagement.py tests/test_studio_controls.py tests/test_main_studio_intents.py` and `node --test tests/web_studio_desk.test.mjs`. Exercise the 1,001-play interruption, independent histories, mirrored repeats, late artist identification, invalid owner, conflicting credits and full owner withdrawal. Check a minute boundary one frame early, a 24-artist collaboration, duplicate IDs, retries, a competing contributor, a withdrawal during replacement, a failed insert, and a stale revision. On a private staging host also check ETag and If-Match forwarding through the HTTPS proxy, rate limits, timeouts and token revocation.

There is no public deployment. This service aggregates explicitly shared snapshots or plays and trusts reported playback. Before public rankings, validate owner provisioning and audience thresholds, verify live device migration, and implement fraud review, retention and account deletion, and an artist identity dispute process. Track gaps across restarts and validate metadata corrections before allowing unattended synchronization. Keep XP out of payouts.

## Private service limits

The service operator may set positive integer limits in its environment. The default leaves each optional limit unset. Configure them before accepting contributions from multiple devices.

| Setting | Scope |
| --- | --- |
| `MARIANA_XP_WRITES_PER_MINUTE` | A contributor's write attempts across workers and devices within 60 seconds |
| `MARIANA_XP_MAX_PLAYS` | Plays per contributor in the merged ledger |
| `MARIANA_XP_MAX_PLAY_SECONDS` | Seconds credited to one play |
| `MARIANA_XP_MAX_TOTAL_SECONDS` | Total decoded seconds for a contributor's play ledger |
| `MARIANA_XP_MAX_CREDIT_SECONDS` | Artist credit ceiling for the earlier totals protocol |

A 429 response includes a retry interval. A 422 response leaves the previous credit intact. Correct the data before resubmitting. Deletion remains available during a write cooldown. Limits cannot prove that playback occurred. Run the private service tests with a temporary database before rollout. Keep contributor credentials and private databases out of the repository.
