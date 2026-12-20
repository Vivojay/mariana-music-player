# DJ studio

Press **F8** in the terminal player to see both playheads, the crossfader and recording status. Use the arrow keys and Enter to load or control a deck. Controls that take a value open in the editor. Esc returns from the editor or transcript to the mixer. You can also type the commands below at Mariana's prompt, in its Electron terminal, or in the TUI command editor (F1).

From the repository in PowerShell, start the terminal player directly:

```powershell
& '.\.venv\Scripts\python.exe' '.\main.py' --tui
```

On a system with the Bash virtual environment, use `./.venv/bin/python main.py --tui`. The native mixer needs FFmpeg, the project's NumPy and sounddevice dependencies, PortAudio, and a default two-channel output that accepts 48 kHz. Loading a deck decodes its first audio stream into temporary disk-backed PCM. A track can be up to two hours and consumes about 23 MB of temporary disk per minute. Closing or replacing the deck releases that storage.

## Make a first mix

Pause ordinary player playback if it is running. Load two different local audio files, two library indexes, or use the bundled six-second practice track on both decks. Each command below runs inside Mariana. The example places deck B three seconds ahead of deck A.

```text
dj load A res/karaoke/practice-duet.wav
dj load B res/karaoke/practice-duet.wav
dj seek B 3
dj cue B set 1
dj loop A 0 6
dj loop B 3 6
dj crossfade 0
dj record start
dj play all
dj crossfade 100 3
```

Let the transition play for a few seconds. Then enter:

```text
dj record stop
dj stop all
dj export
```

The exported path points to a playable stereo WAV. Give `dj export` a new filename to make another copy. On your Windows laptop, use the path to your downloads folder directly inside Mariana:

```text
dj export "D:\C DOWNLOADS\Mariana first mix.wav"
dj share
dj close
```

`dj share` opens the last finished recording in the local browser share page. If the browser and chosen app accept WAV files, press **Share file**. Otherwise use **Save** or attach the exported file in that app. The share link stays on this computer and expires after ten minutes. `dj close` releases the output, finishes an active recording and unloads both tracks.

## Controls

| Command | What it does |
| --- | --- |
| `dj load A FILE`, `dj load B 7`, `dj load A current` | Replaces one deck with a local file. The other deck continues playing while FFmpeg decodes the replacement. Failed loads leave the previous track available. |
| `dj play A`, `dj pause B`, `dj stop all` | Each transport accepts A, B or all. Pause holds the playhead. Stop rewinds. |
| `dj seek A 12.5` | Moves the playhead to a position measured in seconds. Seeking or recalling a cue outside an active loop releases that loop. |
| `dj cue A set 2`, `dj cue A go 2` | Sets or recalls one of eight hotcues. Returning to a cue preserves play/pause. Cues are scoped to the loaded track and deck. |
| `dj loop A 12 16`, `dj loop A off` | Starts a loop at the given boundaries, in seconds. Disabling it continues from the current playhead. |
| `dj gain B 80`, `dj rate A 1.1` | Sets gain between 0% and 200%, or changes playback speed and pitch together from 0.25× to 4×. |
| `dj crossfade 50`, `dj crossfade 100 4` | Sets the equal-power crossfader immediately or ramps to its new position over the specified seconds. Full left is A, full right is B. Reduce deck gain if the sum clips. |
| `dj record start [FILE.wav]`, `dj record stop` | Records the two-deck master after gains and crossfading, including audible silence, to 48 kHz 16-bit stereo PCM. Choose a new filename or use the suggested destination in Mariana's data directory. Stop before the WAV approaches 4 GiB, about six hours. |
| `dj status` | Shows source, play state, position, duration, gain, rate, loop, cues, crossfade, master peak in dBFS, clipped sample frames, recording and output timing warnings. |
| `dj mixxx` | Connects to the Mariana Decks companion. Use `dj mixxx external` to launch standalone Mixxx. |
| `dj mixxx external` | The native prompt starts discovery on a worker, then opens Mixxx with files in A/B order. When Mixxx is missing, use `dj mixxx continue` at the host to review the installation. Mariana pauses its decks and releases their output once Mixxx launches. Finish an active DJ recording before switching. |
| `dj mixxx external background` | Starts standalone discovery on a worker. Review the first source and any other prompts with `dj mixxx continue` on the host. Changing tracks during setup prevents automatic handoff. |

Use `dj mixxx external foreground` for interactive recovery. Native and approved paired controls return to the prompt while a slow bridge reply finishes. Read `dj mixxx jobs` before trying the same command again. Studio shows a filtered deck and master snapshot including available headphone, FX and hotcue controls. See [Mixxx setup and controls](MIXXX_NEXT.md).

### Optional Windows MIDI bridge

The native terminal offers `dj mixxx midi setup` for an installed standalone
Mixxx. It asks before adding the mapping and offers language and menu recovery. Use `dj mixxx midi setup background` or **Set up MIDI** in Windows desktop Flow to defer even the first decision to `dj mixxx continue`.
After the initial approval, setup runs in the background. Use `dj mixxx jobs` to check
progress and `dj mixxx continue` at the native terminal for each pending question.
Use `dj mixxx cancel` to abandon a pending decision. See [Mixxx setup and controls](MIXXX_NEXT.md).
Verify both decks with `dj mixxx midi status`. Use `dj mixxx midi play A`,
`dj mixxx midi pause B`, `dj mixxx midi cue A`, `dj mixxx midi volume A 70`
or `dj mixxx midi crossfader 50` to operate the bridge explicitly.
Recent standalone MIDI feedback appears on both Studio panels for 30 seconds when the companion is absent. The host can refresh it with **Read MIDI**.
The companion commands keep their own connection. A failed companion command
does not send a second command to a MIDI device.

### First use of Mixxx

For standalone Mixxx, enter `dj mixxx external` at the Mariana prompt. If Mixxx is already installed, Mariana opens it with the loaded deck files. If setup is needed, enter `dj mixxx continue` for each host prompt. The host offers the following choices.

- Enter **y** to use the default locations.
- Paste a full path directly, with or without quotation marks. If both locations are supported, choose **download**, **install**, or **both** to say how to use it. Review the locations and answer **y** before installation starts.
- Enter **folders** to choose where to keep the downloaded package and where to install the application. At either supported prompt, enter an absolute path, enter **browse** to open the host folder picker when available, or press Enter to keep the default for that folder. Review the selections and answer **y** to install.
- Press Enter at the initial confirmation to cancel. Mariana keeps the current decks and pairing.

For example, on Windows x64 you can keep the verified installer in `D:\C DOWNLOADS\Mariana Packages` and install Mixxx in `D:\Music Apps\Mixxx`. The wizard can reuse a matching installer on a later setup. Custom folders apply to the current installation. The background worker waits for completion, locates the executable and opens Mixxx in the same session. For a command issued from a paired browser, the host terminal owns the folder choices and approval.

| Host | Package download | Installed application |
| --- | --- | --- |
| Windows x64 with verified Mixxx MSI support | With defaults, WinGet handles downloads when available. A chosen download folder keeps the publisher's checksum-verified MSI. | Select the Mixxx installation directory or keep the installer default. Windows may ask for administrator approval. |
| macOS with Homebrew | Choose a Homebrew download cache or use the configured cache. Homebrew controls its contents and retention. | Choose the directory that receives `Mixxx.app` or keep the Homebrew default. |
| macOS using a publisher disk image | Use the verified Mixxx DMG for Intel or Apple Silicon. You can choose a folder for the download. | The default destination is `~/Applications`. You can select another writable application folder. |
| Ubuntu or Debian with APT | APT uses its configured repositories and package cache. | APT installs Mixxx at its system location. |
| Fedora with DNF or Arch with pacman | The native manager uses repositories already enabled on the host. Fedora typically needs RPM Fusion Free and Arch needs Extra. | The manager owns the installation path. The terminal displays the authorization method before installation. |
| Linux with Flatpak | Mariana can use an existing Mixxx Flatpak. First-time user installation requires a configured, verified Flathub remote. Mixxx lists this distribution as unmaintained. | Flatpak controls its own locations. Local deck files are passed to the app through the desktop document portal. |
| Browser, iPhone, iPad or Android phone | The standalone Console opens the bundled Mariana DJ mixer when you enter `dj mixxx`. Flow also offers **Studio → DJ studio → Open mixer**. | Audio runs on the device through Web Audio. The mixer and desktop Mixxx have independent decks. |
| Apple Watch and Wear OS | Load a compatible HTTPS audio stream to listen to a published mix, or open the bundled practice audio. | The watch preview provides playback. A watch DJ deck and remote Mixxx launch remain open. |

A browser paired on the same desktop sends the command to Mariana on that computer. Installation approval and folder selection stay in the host terminal. A standalone phone runs the portable mixer locally. The separate LAN room companion supports read-only playback status. [LAN room capabilities](PAIRED_DESKTOPS.md)

#### If the Mac has no Homebrew or the cask download fails

The native wizard can install the publisher’s Mixxx 2.5.6 disk image. It selects the architecture, checks the package digest and can accept a locally downloaded image when the online source is unavailable. Keep the wizard open to finish the handoff in the original session.

#### Linux package sources

A native install needs a configured source that supplies Mixxx and permission to install the package. Mariana shows the manager it will run. Use the distribution’s software tools to enable additional repositories when needed. The package manager controls download and application locations. [Mixxx distribution packages](https://mixxx.org/download/)

#### If the Windows installer download is unavailable

When the direct MSI request returns HTTP 403, Mariana asks an available WinGet client to download the same Mixxx 2.5.6 x64 package. WinGet can reach the same publisher server, so a server-side refusal can affect both downloads. Mariana checks the pinned SHA-256 before running Windows Installer and keeps the folders you approved.

If the automatic download still fails, leave the Mariana prompt open. On a supported x64 host, the default WinGet install can also offer a verified local MSI when it returns an HTTP download error such as 403. Visit the official Mixxx download page in your browser and save `mixxx-2.5.6-win64.msi`. If you saved it in the package folder you selected, press Enter at the recovery prompt. If you saved it elsewhere, paste the full path to the MSI on the host. Mariana verifies the file and resumes the original `dj mixxx external` command. Enter `cancel` to return to Mariana. [Mixxx downloads](https://mixxx.org/download/) · [WinGet download command](https://learn.microsoft.com/en-us/windows/package-manager/winget/download)

[Mixxx downloads](https://mixxx.org/download/) · [Windows package manifest](https://github.com/microsoft/winget-pkgs/blob/master/manifests/m/Mixxx/Mixxx/2.5.6/Mixxx.Mixxx.installer.yaml) · [Homebrew cask](https://formulae.brew.sh/cask/mixxx)

## Delivery and outstanding work

| Capability | Status |
| --- | --- |
| Native desktop DJ mixer | Implemented in Mariana's interactive CLI and F8 TUI. An Electron terminal uses the same engine. A paired loopback browser can request the native commands through the normal host approval flow. |
| Portable browser DJ mixer | Console and Flow share a two-deck mixer with parallel decoded waveforms, a local-track picker, visible hot cue pads and a central stereo mixer. Browser tabs and native decks keep separate playheads and recordings. [Portable studio controls](PORTABLE_DJ.md) |
| Timing and recording checks | Automated tests decode real stereo WAVs with FFmpeg. The output callback is driven with test audio buffers. Assertions cover both channels, 50% equal-power mixing, timed fades over block boundaries, sample-accurate cue/loop/seek/EOF, rate interpolation, WAV bytes, file protections and release of the output. |
| Physical release acceptance | Listening tests on Windows, macOS and Linux sound cards, installed Mixxx launch per OS, mobile background playback, headset routing and device latency measurements are pending. |
| Extended DJ controls | Four decks, controller mappings, beatgrid analysis/sync, key lock, headphone pre-fader listening, scratch and effects are available in an independently installed Mixxx. In-process implementations, saved cue libraries and transfer of Mariana's performance state to/from Mixxx are open. |
| Capture and broadcast | This WAV captures the native DJ stereo master. Microphone input, main-player audio, jam-room voices and speech-to-text are separate signal paths. Combining them with the live DJ master, multitrack stems and network broadcast remain open. |
| Device and overload limits | The native mixer uses the OS default stereo output and fixed 48 kHz sampling. An unavailable or busy device is reported when playback starts. If disk writes cannot keep pace or the WAV size limit is exceeded, the recorder reports the interruption and retains the partial capture for recovery. Hardware device selection and high-load profiling are open. |

### Desktop first-install verification

The **Mixxx first-install acceptance** GitHub Actions workflow can be run manually after the workflow is available on the default branch. Select the revision containing the installer changes. Its macOS and Ubuntu jobs start with a clean runner, load two generated WAV files into Mariana, approve the indicated package manager, and check the launched Mixxx process, deck file order and original Mariana session. Each job uploads its log. A passing run verifies that runner configuration. Record live listening and controller checks separately. [Workflow](../.github/workflows/mixxx-first-install.yml)

## Reference workflows

Mixxx documents loading music files into successive decks at startup. Mariana uses that public command-line interface, so users keep their existing Mixxx installation, audio settings and controller mappings. [Mixxx command-line manual](https://manual.mixxx.org/2.5/en/chapters/appendix/commandline_dev_tools) · [Mixxx features](https://mixxx.org/features/)

VirtualDJ's deck controls separate transport, cue pads, effects and loop controls. Mariana's F8 workspace presents its implemented transport, hotcues and manual loop bounds for each deck. [VirtualDJ deck manual](https://virtualdj.com/manuals/virtualdj/interface/decks/decksadvanced.html) · [VirtualDJ pads](https://virtualdj.com/manuals/virtualdj/interface/decks/decksadvanced/pads.html)
