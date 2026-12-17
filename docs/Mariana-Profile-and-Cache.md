# Listening data and optional cloud profiles

## Available locally

The default profile works offline, without an account. Opening Lyrics follows the current track and chapter until the listener closes it. Stop leaves a waiting view. Closing drops queued work and stops follow-up requests. A provider can finish a request already sent. An obsolete result cannot replace the current lyrics or reopen the view. The open state lasts for the running playback session.

Mariana checks adjacent and embedded lyrics and previously selected matches locally. Refresh bypasses the online result cache for the lyrics request. Existing local lyrics retain priority. A missing song can still have no result with a verified artist.

Mariana keeps its existing identity and lyrics tables. Shared listening clients also use listening_api_cache in the current SQLite database. Each entry contains a hashed lookup key, service, compressed JSON result, save time and expiry. The cache trims expired entries on write and prunes over 5,000 rows or 96 MiB of compressed data. The existing final lyric matches and identity records have their own retention rules. A cache failure leaves playback usable.

| Data | Local reuse |
| --- | --- |
| MusicBrainz requests | 7 days for results and 30 minutes for empty searches |
| LRCLIB | 7 days for a direct result, 3 days for search results and 30 minutes for empty results |
| AcoustID | Up to 30 days for recordings and 1 hour for an empty match |
| Chromaprint | Reuse the saved fingerprint of the unchanged file. The cover lookup also caches a new fingerprint for up to 30 days, keyed by file signature. |
| Front covers | Existing validated image cache, keyed by release and media. Default limits are 512 files, 256 MiB and 30 days since last use. Cache a confirmed missing release cover for 30 minutes. |

The listening cache contains personal music metadata and can include lyrics and fingerprints. Treat the local profile as private. The cache key excludes credentials. Compression and hashing do not encrypt a database. Network timeouts and rate limits remain retryable. Other integrations retain their own policies. Before adding another provider, define reusable data, scope, retention, refresh, invalidation, provider permissions and an offline test. Keep sign-in responses, access tokens, session cookies, expiring playback URLs, live state and write operations outside the response cache.

## Downloading a missing cover

Use the dotted download circle on the desktop player or Flow sleeve. This authorizes one lookup for the current item and, for supported writable local media, a front-cover tag change. Streams only get cached artwork. Paired clients cannot request a host file write. Existing artwork continues to open the large preview.

Mariana checks tagged release IDs and recording matches, compares artist, album and duration where available and can fall back to Chromaprint and AcoustID when configured. The fallback sends a fingerprint and duration to AcoustID. The cover lookup does not upload the audio file. An uncertain match can leave the placeholder in place.

A local edit needs space for a same-directory working copy and a full original backup. Before replacement, Mariana reopens the copy, checks the picture and duration and verifies the SHA-256 of the original backup. Originals live in artwork-originals under the current Mariana data directory, named by the original content hash with the extension .original. They are outside the image cache and remain until removed manually. To restore, close the player, copy the appropriate backup to a new filename with the original extension, verify it and keep the current version until satisfied. A locked file gets one retry after switching tracks in the same session. A failed write can leave a cached image without an embedded tag.

## Planned opt-in cloud profile

Cloud sign-in and sync are future work. Installing this update creates no remote profile and uploads no library or database. Public music lookups still contact their respective services.

1. Keep local profiles independent. Offer an explicit cloud profile, browser-based sign-in using an identity provider and PKCE, and an explicit choice to link or import a local profile. Identify accounts by issuer and subject. Never key an account by email address alone. Keep device credentials in the OS credential store, with revocation and device sign-out. Keep provider grants separate from the profile database.
2. Store accounts, multiple profiles per account, membership and device registrations separately. Scope all private records, access checks, exports, object storage and sync cursors to the authenticated profile. Use encrypted connections, protected backups, retention limits and tested tenant isolation.
3. Let listeners select sync categories. Include settings, ratings, favorites, chapter likes, playlists, history, listening durations and seek events, music identifiers, credit corrections, artwork references and lyric selections. Link recordings by stable public identifiers or a confirmed mapping. Retain source, confidence and user overrides. Keep file paths, fingerprints, audio, original backups and local cache dumps on device. Sync provider content only where permitted, storing shareable artwork by digest and a reference when rights require it.
4. Write local changes and a durable outbox together. Merge stream events by unique event ID so retrying cannot double counts. Use revisions, deletion markers and resumable cursors. Preserve both conflicting manual corrections for review. Keep playback and edits functional offline and apply retries with backoff.
5. Support opt-out, unlink, profile export, device removal and remote deletion with a clear choice about retaining the local copy. Verify cross-device replay, interrupted imports, account switching, offline conflicts, deletion propagation and restore before enabling sync.
