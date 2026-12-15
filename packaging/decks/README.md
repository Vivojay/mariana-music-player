# Mariana Decks Windows release

Mariana Decks is an independent companion based on Mixxx 2.5.6. It is built with
distinct product branding. Its native loader and its other changes are included
in the corresponding source archive. Preserve the upstream LICENSE and original
contributor attribution. Distribute the source archive next to the binary.

1. Push the workflow and packaging files to **decks-build-preview**, or run
   **Mariana Decks Windows build** manually once it exists on the default branch.
   The preview branch builds without publishing a release. It checks out pinned
   upstream source, applies the native loader and branding, builds the Windows
   x64 executable, and uploads an unsigned candidate and its corresponding source.
2. Test the candidate on Windows with both applications. Close stock Mixxx
   before running the companion because they share the existing Windows Mixxx
   settings directory. Check startup, window and taskbar identity, About,
   controller setup, speaker output, and both deck loads. Verify an attempted
   replacement of a playing deck is refused. Verify `dj mixxx state` sees a
   crossfader move from Mixxx, then test seek, cue, loop, mixer, FX, recording,
   and `dj mixxx receive` while the other deck keeps playing. Review any remaining upstream
   logo use in visible skins and the licenses of bundled dependencies before release.
3. Use `sign_candidate.ps1` in an SDK shell with SignTool and the chosen
   code-signing certificate installed. Provide the candidate folder, a fresh
   destination folder, and the certificate thumbprint. Keep the unsigned
   candidate distinct from the signed output. Record the signed archive's SHA-256
   and test that archive on a clean Windows x64 system without build tools.
4. Publish both archives and their SHA-256 values on the same Mariana GitHub
   release under a `decks-` tag. Set `RELEASE = DecksRelease(tag, binary_sha256)`
   in `mariana/mixxx_companion.py` only after the signed archive and matching
   source are available. The installer uses this pin from Mariana's code and
   verifies the downloaded package. It does not trust hashes provided by the
   package server at install time.
5. Run `dj mixxx setup companion` from Mariana on a clean Windows machine.
   Confirm that it needs no build tools, and load two library tracks in the
   running companion. Check stock Mixxx still works on a machine without
   Mariana Decks installed.

The candidate workflow does not publish a release or use signing credentials.
