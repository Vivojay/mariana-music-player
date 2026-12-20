# Pulse and Studio FX

In **Pad library**, choose **Factory banks**, select a source pad, and use **Previous bank** or **Next bank** to compare the same position in adjacent banks. The buttons wrap at the ends and follow a result found through search. The source and target pad numbers stay independent. Pin a reference to compare shapes. Only **Replace pad** sends the assignment. The family browser follows the same rule and falls back to the first position in a shorter family.

**Compare factory curves** · In Flow, choose the lane scope and a Pulse bank. **Preview bank** opens the Pad library with no command sent. Choose a pad, select **Pin reference**, then select a different pad or bank. Both graphs use the same vertical scale. Time and Volume keep separate pins for the lifetime of the desk. **Clear reference** releases one pin. **Replace pad** or **Load bank** still requires a separate action. Both-lane preview starts on Time.

The 15 Mariana banks contain 1,080 positions across two lanes. The number of positions alone does not establish equivalence to Image-Line content. Five reference layouts, matching audio renders, additional plugin panels and hardware input remain open. [Validation](TESTING.md).

In a paired session, open **Service inspector**, choose **pulse time curves** or **pulse volume curves**, then **Read snapshot**. Choose one of 15 banks, filter the 36 slots, and select a preview for its full graph and point list. Horizontal positions are percentages of the loop. Time values show beats of delay and Volume values show gain percentages. The 1,080 slots are Mariana factory data. This does not establish exact third-party audio or preset parity.

In **Pulse → Combine banks**, preview both lane names and use **Swap source banks** before choosing **Apply both banks**. In the paired Service inspector choose **effect settings**, load the snapshot and choose **Compare against recipe**. The arrows run from the reference to the selected recipe. Missing overrides display as Default. All comparisons stay local.

In the paired **Service inspector**, read **effect settings** and use **Find a recipe or parameter**. The results filter the existing snapshot by group, name and parameter label. Searching and choosing a recipe do not apply it.

## Copy or swap pads

Open **Pulse → Copy or swap pads** in Flow. Choose Time, Volume or Both lanes and specify source and destination positions from 1 to 36. Copy duplicates a pad including its edited curve. Swap exchanges the two positions. The active pad numbers and knob settings stay fixed. Changing both lanes creates one undo step. Identical edits leave the undo step alone.

```text
fx pulse copy volume 1 36
fx pulse swap both 2 31
fx pulse undo-bank
```

Native and portable players support the same edits. In the paired **Service inspector**, read **effect settings** and choose a recipe to see its parameter overrides without applying them. See [plugin acceptance](PLUGIN_ACCEPTANCE.md) for outstanding factory and audio checks.

## Inspect all factory positions

Open **Studio → Service inspector** on an approved paired controller. Choose **pulse pads**, then **Read snapshot**. Pick a bank and lane. Search by position or name in that lane. Choose **effect controls** to browse all 54 control ranges, defaults and choices. Searches run on the displayed snapshot and never change the rack. These are Mariana factory labels. They do not establish exact Gross Beat audio or preset equivalence.

## Combine two factory banks

Open **Studio → Pulse → Combine banks**. Select the two sources, then choose **Apply both banks**. Time and Volume each accept 1–15. For example, `fx pulse combine 4 15` sets all 36 Time pads from bank 4 and all 36 Volume pads from bank 15. It does not enable a bypassed rack. Both source numbers must be valid. A repeated identical choice preserves the prior undo entry. `fx pulse undo-bank` restores both lanes, including custom edits. All 225 selections were tested in the portable engine. The number of combinations says nothing about third-party preset equivalence.

## Play and search the banks

**Perform with a MIDI keyboard** · In a supported browser with MIDI access, open **MIDI pads** and select **Connect MIDI**. Approve access and explicitly select a controller. Choose any channel or one of 16 and a first note between 0 and 92. By default notes 36 through 71 select pads 1 through 36. Choose Time, Volume or both. Use Latch to keep the selection or Hold to return to the previous selection when you release the last note. Overlapping notes use the most recent held key. Note-on at velocity zero counts as release.

The browser requests input without system exclusive messages and sends ordinary Pulse commands through the existing review path. Device names stay local. An outstanding request can defer a rapid burst to the last selected pad. Try the paired controls at a slow tempo before a performance. Leaving Pulse disconnects the input and leaves the last pad active. Use the pad buttons when MIDI access is unavailable. Test reconnects, permission denial and controller latency on real hardware before live use.

Open **Studio → Pulse** on the host or on a paired controller approved for output and library access. In standalone Flow, expand **Studio → Sound design → Pulse · Time and volume banks**. The two cards identify the current Time and Volume banks separately. An edited lane can read **Custom**. Each graph shows the selected pad’s programmed curve before live smoothing and mix. A downward move on the Time graph moves playback further into the rolling history.

1. Save the current rack in **Effects** if you want to keep your edits.
2. In **Pulse**, choose **Both lanes**, **Time only** or **Volume only**, select the bank and click **Load bank**. Loading a bank preserves bypass. Use **Enable** to hear the result.
3. Turn on **Link pad numbers** for a single synchronized change to both lanes. The toggle applies to subsequent pad presses in this panel. For two different positions, expand **Trigger different pads together**, choose Time and Volume and press **Trigger pair**. Both pads change in one host update.
4. To copy a single factory curve, use **Assign time pad** or **Assign volume pad**. In **Pad library** choose **Factory banks**, then search by name or by position, such as `bank 4 pad 31`. Check the lane, target pad and graph before **Replace pad**.
5. **Randomize** replaces every position in the chosen lanes. **Hybridize** retains odd-numbered pads. **Undo switch** restores the last bank change, including a randomized bank. It does not restore unrelated edits or survive a restart.

| Command | What to expect |
| --- | --- |
| `fx pulse find time 1/2 speed` | Matching factory positions and their codes |
| `fx pulse assign time 2 bank-4-pad-31` | Copy the Momentary half-speed curve into Time 2 and select it |
| `fx pulse pair 2 7` | Select Time 2 and Volume 7 atomically |
| `fx pulse hybridize volume` | Replace only the 18 even positions in Volume |
| `fx pulse randomize time` | Sample 36 Time presets without replacement |
| `fx pulse undo-bank` | Swap the last two bank states |
| `fx pulse set phase -0.25` | Change the phase by a quarter beat |

Each of the 72 loaded pads shows its own envelope. **Find a loaded pad** dims unrelated entries without moving a trigger. Search for `time 31` to isolate Time 31. The Pad library shows thumbnails for result sets of up to 36 entries and a larger graph for the selected item. Assigning one curve now records its own undo state. Loading the current bank again or repeating a successful assignment preserves that state.

The 15 banks contain 1,080 positions across both lanes. The last six use the 216 assignable curves per lane. The first nine include repeated and neutral positions. Counting every position as a distinct effect would overstate the library.

## Pulse in the portable player

Use a local audio file or the built-in tone generator. Open **Studio → Sound design** in portable Flow. Expand **Pulse · Time and volume banks**, choose bank 4 **Momentary**, then press **Load bank**. Choose Time 31 and Volume 1, then **Enable**. You should see the current pad numbers, delay in beats, envelope gain and cycle position. Remote links and local video stay on their original playback paths. The separate microphone monitor receives the ordinary rack only.

Use **Tap tempo** on any Pulse panel to count two to nine evenly spaced beats between 40 and 240 BPM. Press **Set … BPM** once to apply the average. A gap outside that range starts a new count. **Align** takes the current playing position as the downbeat. A quantized pad change can remain queued until the next beat or bar. The local meter reports the pads that are audible, even when a new pair has already been selected.

Run these lines individually in the portable Console to try a generated sound, load a factory pair, edit the gate, then restore the saved combination.

```text
tone sine 440 --seconds 50
fx pulse bank 4
fx pulse pair 31 1
fx pulse bpm 120
fx pulse on
fx pulse steps volume 3 100 0 75 0
fx pulse meters
fx save halftime
fx off
fx load halftime
fx pulse off
```

The portable Console includes completions for the 38 Pulse command patterns. `fx pulse open` and `fx pulse close` expand and collapse the local editor. **Pad library**, the point and step editor, linked triggers, lane-specific changes, undo and the transport controls all share one local state. The assignable curves and factory layouts ship in the offline player. Rack saves include both banks, selected positions, controls and enablement in the current browser profile. Save before reloading the page. Older layer-only saves bypass Pulse. Native and browser saves live separately.

The local AudioWorklet runs the insert after the effect layers. It uses a bounded stereo history of 12 seconds for eight beats at the slowest tempo. It reads the current sample when a requested delay predates available history. Curve tables are prepared outside the render loop. High quality enables eight-tap interpolation. The worklet handles both mixes, attack and release, phase, tension, compensation, declick and DC filtering. Pausing bypasses delayed audio. Resuming or seeking starts fresh history at the player position. Use normal playback speed for timing comparisons. Automatic tempo detection, variable-rate compensation, MIDI and momentary hold or scratch controls still need separate portable implementation or validation. A paired tab continues to use the native engine.

To rebuild, run `python tools/build_web_player.py --serve --view flow`. Use the printed localhost address, or serve the built player over HTTPS. A browser with AudioWorklet support is required for local playback effects.

## Edit either Pulse lane in Flow or the terminal

In **Studio → Pulse**, expand **Edit time curve** or **Edit volume curve** under the active graph. Pick a point or **Add a point**, set the position and level, and choose an outgoing shape. An interior point also offers **Preview removal**. **Step pattern** builds a new gate or delay sequence of 2 to 16 equal lengths. **Transform** can invert the curve, double its speed across the cycle, or return it to neutral.

Check the draft graph, then choose **Apply** once. The host saves the edit to the active bank and preserves bypass. Enable Pulse to hear it. The panel refreshes after a command, so apply drafts before switching panels or pads. **Discard draft** drops the preview. **Undo bank edit** swaps the last two bank states across both lanes. A second bank change overwrites that single undo slot. Use `fx save NAME` for a lasting snapshot.

| Terminal example | Result |
| --- | --- |
| `fx pulse steps volume 4 100 0 75 0` | Select Volume 4 and write a four-step gate |
| `fx pulse curve volume 4` | Inspect numbered points and the pad version |
| `fx pulse point volume 4 2 25 20 smooth` | Set the second point at 25% to 20% volume with a smooth transition to the next point |
| `fx pulse point volume 4 add 40 45 in` | Insert a point at 40% with an accelerating transition |
| `fx pulse remove volume 4 3` | Delete the new interior point |
| `fx pulse steps time 3 0 0.25 0.5 0.75` | Select Time 3 and step back in quarter-beat increments |
| `fx pulse transform time 3 repeat` | Fit two copies into the cycle |
| `fx pulse transform time 3 invert` | Subtract each delay from the largest delay in this curve |
| `fx pulse transform time 3 flatten` | Reset to zero delay. Volume resets to full gain |

Use positions and volume in percent and delays from 0 to 8 beats. Shapes are `line`, `hold`, `smooth`, `in` and `out`. Keep between 2 and 129 ordered points including fixed endpoints at 0% and 100%. Spacing must be at least 0.01% of the cycle. Doubling requires matching endpoint values or a final held segment. The controller includes the version shown by `curve` immediately after the pad number. If another editor changed the selected slot or its contents, refresh and reapply the intended edit. CLI users can include the same version for conditional writes.

## Effects and offline tools

The CLI, host and approved paired rack expose 54 parameters and 89 factory recipes. In **Effects**, filter by processor, choose **Edited values** to see differences from defaults, or search by parameter. Type an exact number next to a slider to set fractional values. `fx presets FILTER` searches by family, recipe or parameter. `fx add NAME` appends a layer, up to four. `fx preset NAME` replaces the stack. The portable player's local worklet also implements the new parameters. The snapshot above the processor selector shows the last block's input and output peaks. **Refresh meters** fetches a new reading. Multiband gain reduction appears below the charts. Under **Voice**, choose a key and scale and press **Apply tuning** to apply both at once. As with `fx tune`, this restores an inactive correction amount to 100%.

| Parameter | Range | DSP behavior |
| --- | --- | --- |
| `balance` | −100 to 100 | Attenuate the opposite channel, with unity gain at center |
| `auto-pan` | 0 to 100 | Sinusoidal stereo movement added to balance |
| `pan-rate` | 0.05 to 12 Hz | Oscillator speed, inactive until auto-pan is raised |
| `center-cancel` | 0 to 100 | Attenuate the mid signal. Mono content cancels at 100 |
| `swap` | 0 to 100 | Cross the channels. 50 folds to mono and 100 reverses them |
| `soft-clip` | 0 to 100 | Move the start of smooth peak compression from full scale down to zero |

Try `fx preset slow-orbit`, `fx set pan-rate 0.75`, then `fx add soft-peak`. On headphones, listen for movement while inspecting levels with `fx meters`.

**Plug-ins & render** is a desktop-only form for a trusted ZIP plus its SHA-256, an installed plug-in or local VST3/AU effect, or an FFmpeg tempo bounce. Use an idle Mariana terminal. Review the generated command and confirm. The host console displays paths and reports errors. Editing a field clears the review. Choose a new WAV output. Use a local ZIP instead of URLs containing credentials or query strings. Loading a native plug-in executes vendor code. Use a trusted source. The optional Pedalboard renderer runs offline with the plug-in defaults. See [Sound design](SOUND_DESIGN.md) for installation and platform details.

## Three-band compression

The native monitor, microphone and portable worklet share a stereo-linked compressor. In **Studio → Effects**, select the **Multiband dynamics** preset family, choose **low guard** and apply it to the rack. Choose **Multiband** under **Processor** to see all three transfer curves, crossover frequencies and band audition buttons. Each chart plots wet output level against input level from −60 to +12 dB. The diagonal is unity and the amber line marks the threshold. Curves show steady-state gain before the wet blend. The main layer mix, gain and clipping still apply.

| Command | What changes |
| --- | --- |
| `fx preset low-guard` | Reduce strong bass with the other two ratios at unity |
| `fx set low-split 170` | Change the low crossover. The allowed range is 40–800 Hz |
| `fx set high-split 4800` | Change the upper crossover within 1,000–12,000 Hz |
| `fx set low-threshold -25` | Start low-band compression around −25 dB. Each threshold accepts −60 to 0 dB |
| `fx set mid-ratio 2.5` | Compress the middle at 2.5 to 1. Each ratio ranges from 1 to 20 |
| `fx set high-trim -1.25` | Trim the top after compression. Each band accepts −24 to +12 dB |
| `fx set band-window 8` | Set the RMS detector time constant to 8 ms. Range 1–100 ms |
| `fx set band-release 200` | Recover 12 dB in 200 ms. Range 10–2,000 ms |
| `fx set band-knee 6` | Soften the threshold over 6 dB. Use 0 for a hard knee and up to 24 dB for a gradual transition |
| `fx set band-monitor low` | Hear the low band in the wet path. Use `mid`, `high` or `all` to switch back |
| `fx set multiband 100` | Hear only the processed path within this stage. Set 0 for bypass or a value between for parallel compression |
| `fx meters` | Read low, middle and high gain reduction in dB. Muted bands show zero |

The two first-order low-pass filters split the stereo pair by subtraction. With all ratios at 1 and trims at 0, the three bands sum to the unfiltered signal. At low sample rates the split frequencies are capped at 45% of the sample rate. The native processor uses SciPy. Save and recall settings with `fx save` and `fx load`. A solo setting is part of the saved rack, so return to **Full spectrum** before saving a mix.

Use `fx presets multiband` to find the nine starting points. `glue-bus` and `parallel-punch` blend dry and compressed audio. `low-guard`, `presence-tame` and `bright-tame` target one region. `smile-eq` uses trims only. `bass-check`, `mid-check` and `treble-check` isolate bands for listening.

## Verification and remaining work

- `node --test tests/web_portable_pulse.test.mjs` checks all 540 equal-number factory pairs, a native stereo reference at 48 kHz, command validation, undo, profile saves, phase timing, 12-second history rollover, transport reset and local panel interactions. The tests run the worklet code in a JavaScript VM with audio and DOM adapters. See [portable reference measurements](PLUGIN_ACCEPTANCE.md#portable-pulse-reference).
- After the web build, run `npx playwright test --config web/player.e2e.config.ts portable-pulse.spec.ts` with Chromium installed. This test plays a generated tone through the browser audio graph, changes pads from Flow and Console and checks the live meter after bypass and recall. It is pending on a browser-equipped machine. Also check audio with headphones, backgrounding and touch controls on the Android WebView.

- `tests/test_pulse_commands.py` exercises each lane separately at 75, 120 and 180 BPM. Its 3,240 synthetic renders at 1 kHz test finite values, shape, bounded peaks and DSP faults. The low sample rate keeps the routine suite fast. It cannot establish audible quality. `tests/test_pulse_matrix.py` covers simultaneous Time and Volume selections.
- `tests/test_effect_studio.py` checks all recipes on synthetic stereo, including channel mapping, split-buffer continuity and the clipping transfer function. `tests/web_effect_studio.test.mjs` exercises the browser worklet. `tests/web_studio_desk.test.mjs` checks UI commands, path validation and paired visibility.
- `tests/test_studio_multiband.py` checks four sample rates, unity reconstruction, linked stereo, hard knee, release timing, resets, meter reporting and preset recall. `tests/web_effect_studio.test.mjs` compares the portable output at nine sample positions against a 48 kHz native two-tone render to within 0.000001. Run `tests/test_studio_fx_edges.py` for failed installs, failed renders, sample pack integrity and import rollback. `tests/test_studio_providers.py` exercises local suggestions, note release and window shutdown using test doubles.
- Compare the five remaining bank layouts and every populated pad with authorized [Gross Beat reference](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/plugins/Gross%20Beat.htm) material. Save the vendor version, settings, dry and wet 48 kHz renders, timing error, transient peaks and gain traces at each tempo. No vendor audio comparison has passed yet.
- Audit each [edition-table entry](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/app_editions.htm) independently. The current balance, auto-pan, clipping, stereo tools, reverb, tuning and Pulse cover related workflows. There is no claim of vendor preset, binary, parameter or sound equivalence. Open areas include independently configurable crossover slopes, sidechains, editable filter routing, instruments, sample editors, video tools, full automation, configurable MIDI maps, measured latency and real-device portable Pulse tests.
- Exercise host installation, an actual plug-in render, the idle-terminal requirement, concurrent bank changes, controller revocation and long-running playback on target hardware. The paired UI omits installer and path forms. Apply the usual session permission policy separately to any free-text commands.
