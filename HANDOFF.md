# Handoff: HHKB scan rate and calibration work

State at the end of the session of 2026-12-05, branch `feat/hhkb-per-key-rt` (blandjelly/dmk).
Hardware: the owner's **HHKB Hybrid ANSI** (AHUX01), USB, VIA in Chrome. The owner flashes `.hfb`
files built from the stock `HHKB800_FW_A048.hfb` plus our STM32 `.bin` (`tools/hhkb/patch_hybrid_hfb.py`
or `tools/hhkb/hhkb.html`). Built files live in `build/` (ignored by git); rebuild them as needed.

## Next session: hardware test of the report merging and the OpAmp settle (2026-12-05)

The owner flashes the new Hybrid ANSI build and checks, in this order:

1. **Calibrate all keys again** (the OpAmp settle shifts resting readings, R0 C0 most). Then judge
   R0 C0 (L-Shift) with a diagnostic build or `[REST]`: base and peak should now repeat between
   calibrations (before: base 249-335, peak 2416-2938). If R0 C0 still varies, try 60 us
   (`HHKB_OPAMP_SETTLE_US=60` in the `-d` list).
2. Wireshark capture `rt_on_1000_chords` again and run `tools/hhkb/usb_report_gaps.py`. Expected:
   still no gap below 3 ms (the per-report limit is unchanged), but more reports with 2+ key
   changes and chords delivered in 1-2 reports instead of one per key.
3. Normal use: typing, fast taps of one key during chords (none may be lost), Shift+letter order,
   media keys, sleep/wake, Bluetooth.
4. Double activations: the owner sees different keys fire twice in normal typing with RT off.
   Capture a few minutes of typing and run `usb_report_gaps.py --repeats` (keys released and
   pressed again within 20 ms; `--repeats 50` for a wider window). The earlier captures already
   show the pattern: a press of 3-7 ms, 4-8 ms up, then the real press (e.g. `rt_off_1000` Z at
   36.0 s: 4 ms / 4 ms; `rt_on_1000_trill` X 11 of 75 presses). The key crosses the actuation
   point, drops back below the release point and crosses again on the way down: a threshold or
   hysteresis/calibration issue, not USB. Deliberate fast re-presses left keys up for 22 ms or more.

### USB captures (Windows, Wireshark + USBPcap, two series, the second on 2026-12-05)

`usb_report_gaps.py` read the real USBPcap files without changes; timestamps are aligned to USB
frames (no bunching), so gaps are exact to about 0.1 ms.

| Capture | Reports | Shortest gap | ~1 ms | ~2 ms | ~3 ms | 2+ changes/report |
| --- | --- | --- | --- | --- | --- | --- |
| rt_on_1000 | 1351 | 2.98 ms | 0 | 0 | 32 | 5 % |
| rt_off_1000 | 1437 | 1.81 ms | 0 | 3 | 129 | 6 % |
| rt_on_500 | 1646 | 1.00 ms | 6 | 346 | 21 | 13 % |
| rt_off_500 | 1239 | 0.98 ms | 5 | 260 | 5 | 12 % |
| rt_on_1000_chords | 1342 | 2.95 ms | 0 | 0 | 11 | 7.5 % |
| rt_off_1000_chords | 1105 | 1.93 ms | 0 | 11 | 112 | 9 % |
| rt_on_1000_trill | 288 | 2.99 ms | 0 | 0 | 6 | 0 % |
| rt_off_1000_trill | 194 | 3.00 ms | 0 | 0 | 1 | 0 % |

- **At 1000 Hz the keyboard sends at most one report per 3 ms**, chords and trills alike; RT off
  leaves a little more room (a few 2 ms gaps). At 500 Hz reports follow the 2 ms scans (mostly even
  gaps, 21 % exactly 2 ms).
- Cause (from the code, not measured directly): the scan (priority 3) takes about 860 us of every
  1 ms; the key task and the USB task (priority 2) share the rest. Each scan with a change queues
  one report (`MATRIX_REPORT_BATCH` merges changes within one scan only), and `usb_keyboard_flush`
  sends one report per completed transfer. That cycle needs about three of the short windows, and
  a chord queues one report per key: 8 keys took at least about 21 ms.
- Upstream (`aroum/dmk` main/dev, 236 commits since our merge base) has not changed this: same
  `usb.c` batching, same one-report flush. Its SOF lock aims at the age of one report, not
  throughput; its matrix priority changes (`1e1f811`, `5519dcc`) match what our fork already does.

### Changes of this session

- `app_usb_tinyusb.c`: `usb_keyboard_flush` keeps the report taken from the queue in `s_staged`
  until TinyUSB accepts it and merges waiting keyboard reports into the newest one, unless the
  modifiers change or a key would change twice (press+release of one key, or release+press) against
  `s_last_sent`. Consumer reports keep their place. Test: `tests/hhkb_classic/test_usb_report_queue.py`.
- Ported from upstream `a64b546`: bounded enqueue retries (`KEYBOARD_REPORT_ENQUEUE_TRIES` 8) with
  a full-state resync when the host stops polling, queue reset atomic with producers, and the
  dynamic layer index check in `layers.c`.
- `classic_matrix.c`: `HHKB_OPAMP_SETTLE_US` (default 30): after the OpAmp switches on, TIM2-paced
  scans wait until 30 us have passed before the first key (the scan preparation counts towards it).
  Battery scans are unchanged. Emulator: scan 720 -> 744 us on Hybrid ANSI (hardware about +27 us,
  so about 880 us; headroom to 1 ms about 120 us). `hhkb_matrix_scan_raw` +32 B (RAM function).
- Flash: the changes cost about 400 B. As upstream does (`fd851b2`, `5da676c`), cold
  configuration/storage code is now built with LTO (`vial.c`, `ec_settings.c`,
  `hhkb_keymap_storage.c`, `hhkb_via_controls.c`; `-Oz` for `vial.c` and keymap storage), set in
  `keyboards/hhkb/modules/ec/module.cmake`. The scan, matrix task, ISRs and FreeRTOS port are not
  in LTO. Every weak function of `vial.c` that HHKB overrides is overridden from one of these files
  (checked: the strong code is linked). Do not add `usb_descriptors.c` to LTO without upstream's
  `296fccc` (its weak diagnostic stubs were inlined).
- Sizes with GCC 13.2 (free flash / free RAM of 20480): Hybrid ANSI 80 B / 408 B, Hybrid JIS
  16 B / 48 B, Classic ANSI 11288 B / 664 B, Classic JIS 11048 B / 160 B. Hybrid JIS is again at
  its limit.

## What was done

| Commit | Change | Hardware result |
| --- | --- | --- |
| `ff8e5ae` | Scan config rebuilt only after a settings change (revision bumped in `hhkb_settings_mark_dirty`); per-key profile from a table; `rt_update_curve` really in RAM | Not enough alone |
| `bebc3a8` (PR #1, merged) | Hybrid fits Bank 2 with GCC 13.2 | - |
| `12ee6a7` | Key logic for a sample runs while C57 discharges for the next key | **1000 Hz**: scan `raw` about 715-740 us (max about 800), was about 1040 |
| `4fc7182` + revert `157ce23` | Tried a fixed 6 us release-to-strobe gap with interrupts off | Failed: per-key work on hardware is about 6 us, so 18 of 75 keys per scan overran; scan grew to 895 us and the USB task loop fell from 500 to 110 Hz. Reverted |
| `079e8a9` | Docs: EC stream shifts resting readings | - |
| `93a55eb` | Calibration samples stored during the scan, bookkeeping after the loop (not on Hybrid JIS: no RAM) | Resting offset after calibration -50 -> -40 counts |
| `de60609`, `4beb315` | "Print status to HID Console" lists keys still missing (`[CAL] missing: R.. C..`) and, after Finish, keys left unchanged (`[CAL] unchanged:`); procedure in via-debug.md; `hybrid.c` built with `-fno-data-sections` (about 200 B flash) | Works |
| `e5e64ee` | Resting keys take the same code path just below and above their baseline (no shortcut in the scan, no early return in `normalize()`) | Verified 2026-11-23: `avg` -5..0 (was -40..+38), R0C1 178-189 at rest (no 147/183 alternation) |
| `7c94823` | `CLAUDE.md`, this file, `tools/hhkb/scan_emu.py`, `[REST]` line in `HHKB_SCAN_DIAGNOSTICS` builds | - |

## Measurements and findings

- **Stock DMK (`7878092`) does not reach 1000 Hz on this board either**: `raw` about 1065 us,
  `matrix=` 500-660 Hz. The scan was over budget before the per-key RT work. Upstream may want
  `12ee6a7` and `e5e64ee`.
- Breakdown of the old scan on hardware (diagnostic build, per scan): analog sampling about 615 us
  (about 8.2 us per key: 2 us discharge, 3 us settle, ADC, overhead), key logic about 225 us,
  column settle waits about 84 us.
- **ADC readings depend on scan timing.** Measured on hardware with a non-intrusive snapshot
  (`[REST]`, one store per key):
  - EC Matrix Stream on: resting keys read about +95 counts (3-4 % travel) higher. Judge resting
    values with the stream off.
  - Inline calibration bookkeeping made calibration scans slower than normal ones, so the baseline
    came out about 10 counts too high; fixed by `93a55eb` (not on Hybrid JIS).
  - R0 C1 at rest alternated between about 147 and 183 counts. The previous key's processing took
    a shortcut at or below its baseline and the full curve path above it (about 16 instructions
    more), and resting noise crosses the baseline all the time. The average offset from a fresh
    baseline swung between -40 and +38. `e5e64ee` makes both paths the same length (emulated:
    16 -> 2 instructions difference). Stock DMK has the same coupling.
- RT logic was checked against `[EC]` logs: press/release sensitivity, bottom dead zone and
  classic hysteresis behave as configured.
- `scan_emu.py` reproduces relative changes well but runs 10-30 % faster than the hardware
  (per-key logic about 3.7 us emulated vs about 6 us measured).

## Open items

1. **Calibration scans overran 1 ms; R0 C0 rests 85 counts below its fresh baseline.** Owner's logs
   (2026-11-23, diagnostic Hybrid ANSI, `e24d47d`, keyboard untouched):
   - `[SCAN] actual` 1000 Hz, `raw` 860-875 us (max about 905), `work_max` about 910 us, USB loop
     about 310 Hz. `miss` (cumulative since power-up) stood at 33999 after a calibration and at 416
     after a replug, and did not grow while idle: the misses came from calibration scans.
   - `[REST]` `avg` +1..+4, `min` -82..-114 always at R0 C0 (L-Shift, the first key of each scan,
     read soon after the OpAmp is switched on), `max` +33..+51 nearly always at R1 C3 ("1").
     R0C1 182-193 with base 182: the +28 jumps every 7 s seen earlier did not return.
   - Emulator (`scan_emu.py`, `e24d47d`): normal scan 737 us, baseline capture 845-883 us, peak
     phase 971 us at rest. On hardware (about x1.18) both phases pass 1 ms, so calibration ran at
     500 Hz with the OpAmp off for about 1.1 ms between scans instead of about 0.13 ms.
   - Change (this commit): the OpAmp is switched off before the calibration work, and that work
     is cheaper (`hhkb_cal_process_scan`: a tight loop for the baseline; for peaks, half of the
     keys per scan and a compare-only path for keys that cannot change). Emulated: capture
     783 us, peak phase 795 us at rest (normal 732 us). Expected on hardware: `miss` no longer
     grows during calibration and R0 C0 rests near its baseline.
   - **`457f147` broke calibration on hardware**: its scans took about 990 us (the emulator said
     about 795), so at 1000 Hz the matrix task left almost no CPU. USB loop 20-97 Hz (normally
     about 320), Key Tester showed stale or stuck keys, and after about 20 s the keyboard stopped
     responding until replugged. Fixed in the next commit: the peak phase scans every other
     period (500 Hz, as the old overrunning code did in effect); the 16-scan baseline capture keeps
     1000 Hz.
   - **`b30c317` verified on hardware (2026-11-24)**: calibration of all 60 keys ran smoothly, peak
     phase 482-500 Hz, USB loop 470-540 (normal 450-475), save `60/60`, `record!=RAM:0`. After it,
     at 1000 Hz: `raw` about 853 us (max about 890), `avg` -1..-2, `min` about -35 (R2 C1, "W"),
     `max` 25-47; neither R0 C0 nor R1 C3 stands out any more. `miss` grew about 1400 during the
     calibration (scans over 1 ms while `[CAL]` lines print) and not after it.
   - **New finding: at 500 Hz R0 C0 reads +90..+130 above its baseline** in every `[REST]` line of
     the peak phase (the OpAmp is off for about 1.1 ms instead of about 0.14 ms before the scan). In
     one calibration R0 C0 counted at exactly its threshold (`peak: 481 (base: 331)`) while the owner
     was pressing Return; in a second one, 85 s untouched, it stayed at 0/60. So the margin is about
     20 counts: an unpressed L-Shift can count by itself and get a range of about 150 counts.
   - Fix (next commit, `matrix.c` only, normal scans unchanged): the peak phase uses the timer
     divider (2) instead of an extra wait, and in the skipped period the OpAmp stays on with C57
     held discharged. Before the next scan the OpAmp goes off for the same time as before a normal
     scan (`s_opamp_gap_ticks`, measured from normal 1 kHz scans: next compare minus the end of the
     scan). `hhkb_matrix_scan_raw` compiles to the same code; emulated scan 720.0 us release,
     732.1 us diagnostic, unchanged. A scan that overruns 1 ms (`[CAL]` printing) no longer costs a
     third period. Slower scan rates no longer halve during calibration.
   - **`d2d362c` verified on hardware (2026-11-24)**: normal scans unchanged (`raw` 846-858 us,
     max 882-891). Peak phase exactly 500 Hz, `miss` 718 -> 718 over the whole calibration (was
     about +1400), USB loop 520-530. R0 C0 no longer stands out in the peak phase (once -41, never
     the max). The peak-phase maximum is now +65..+77 at column 14 keys (R3 C14 Return, R0 C14,
     R1 C14) and about +50 at R0 C10, repeating in a 3-line cycle: the margin to the +150 threshold
     went from about 20 to about 75 counts. Save 60/60, `record!=RAM:0`; after it at 1000 Hz `avg`
     0..-2, `min` -15..-19 (R2 C10), `max` 24-32.
   - R0 C0 peak in that calibration was 2465 (earlier 2891, other keys 2500-2960). Checked
     2026-11-24 with `4fd5f99` (`[REST]` prints the R0 C0 sample, also while pressed; stream off):
     L-Shift held down reads 2394-2515 at normal 1000 Hz and 2447-2464 in the peak phase (peak
     saved 2476); at rest 306-350 in both (base 335). So the peak phase now matches normal
     scanning, and the old 2891 was inflated by the long OpAmp-off gap: the old L-Shift range was
     too large. With the EC stream on, the same key reads +110 at rest (shown as "5% UP", its
     range is the smallest) and 2600-2950 pressed, alternating between about 2650 and 2920:
     the stream changes the OpAmp-off gap and R0 C0 is very sensitive to it. Do not judge R0 C0
     with the stream on.
   - Right after flashing, before calibration, R0 C0 at 1000 Hz drifted from +76 to -46 within
     about 30 s while `avg` went from -3 to -7 and back: common-mode drift after power-up, not the
     filler (it only runs during calibration). Worth watching if it repeats after a replug.
   - Matrix task stack (1024 B): the emulator measures 816 B in the peak phase with `[CAL]`
     printing, plus 96 B for `matrix_task` and about 64 B for an interrupt and context save. An
     overflow resets the keyboard. Keep printf calls off this path or give the task more stack.
   - If R0 C0 still reads low, give the OpAmp a fixed settle time before the first key.
   - If R1 C3 stays at +40 after this, it is probably the key itself, not timing.
2. **"59/60 saved custom ranges" right after a 60/60 calibration** was one key, R1 C4 ("4"), resting
   at 99 counts: the save was complete (`[CAL] record!=RAM:0`), but loading and the status label
   accepted only baselines >= 100, so after power-up that key fell back to the default range
   (baseline 800). The floor is now `HHKB_CAL_BASE_MIN` 20. Confirmed 2026-11-24: R1 C4 captured
   base 95, saved 60/60, and after a replug the calibration loaded and "4" works normally.
   `hhkb_calibration_finish` still accepts any captured baseline; one below 20 would be saved and
   then dropped the same way.
3. **Calibration often misses keys** that Key Tester shows pressed (59/60, earlier 45/60 and 57/60).
   The emulator shows the logic counting all 60 keys (`scan_emu.py cal`). A key counts once its
   reading exceeds the captured baseline + 150 counts (`RT_MIN_RANGE`), so a full press should
   always count. Suspects, in order:
   - VIA's "Calibration status" label is not live; it refreshes only on a submenu change or page
     reload. Use "Print status to HID Console", which now lists missing keys.
   - A key touched during the 16-scan (16 ms) baseline capture right after Start gets a high
     baseline and can then never pass the threshold. Possible firmware fix: delay or lengthen the
     capture, or reject keys whose capture reads far above their previous baseline.
   - Ask the owner for the `[CAL] missing:` output and the Calibration Monitor log of one session.
4. **Hybrid builds are at their flash limit** with GCC 13.2. Since 2026-12-05 cold settings/storage
   code is built with LTO; after that session Hybrid ANSI has 80 B free, Hybrid JIS 16 B (RAM 48 B
   free on Hybrid JIS). Any further change needs savings elsewhere.
5. Not tested on hardware: Classic and JIS builds of these changes. Battery (Bluetooth) mode
   passed on 2026-11-24 with the release build of `0329054` (see below).
6. The scan budget at 1000 Hz now has about 200-250 us left on Hybrid ANSI. The EC stream and
   heavy console output still push the rate below 1000 Hz; that is expected for a debug feature.
7. **Double activations in normal typing** (reported 2026-12-05 on the release build `0329054`):
   different keys, Rapid Trigger off, now and then a letter appears twice. Not tied to one key.
   - Seen in the owner's USB captures with `usb_report_gaps.py --repeats` (keys released and pressed
     again within 20 ms). Every case has the same shape: a press of 3-7 ms, 4-9 ms up, then the
     real press. RT off: `rt_off_1000` Z at 36.0 s (4.0 / 4.0 ms, then 49 ms), X at 39.7 s
     (19 ms up, borderline); `rt_off_500` K at 25.8 s (8.9 ms up). RT on: `rt_on_1000` I, 9, 4, 3
     (press 4-7 ms, up 4-8 ms); `rt_on_1000_trill` X 11 of 75 presses, Z 4 of 69. Deliberate fast
     re-presses of one key (chord captures) left it up for 22 ms or more, so 20 ms separates them.
   - So the key crosses its actuation point on the way down, falls back below its release point
     for a few scans and crosses again. In classic mode (`rt_update_curve`) release needs
     `act_pm - release_pm`, default 0.4 mm (100 permille) below the actuation point, so the
     normalized reading drops by at least that much for a few ms. Not a USB effect (the reports
     only carry what the key logic decided; the new report merging never merges a key that changes
     twice).
   - Candidates, none checked yet: (a) a reading dip or glitch while the key passes the tactile
     point; (b) crosstalk: another key of the same column or row changing at the same moment shifts
     the reading (readings depend on scan timing and neighbours, see "ADC readings depend on scan
     timing"); (c) a small calibrated range on the affected keys (100 permille is then only a few
     counts); (d) the owner's VIA settings (small release hysteresis, per-key actuation points).
     With RT on, the RT release sensitivity is smaller than the classic hysteresis, which fits the
     many cases in the RT trill capture.
   - Next: the owner captures a few minutes of normal typing on the new build (after a fresh
     calibration) and reports the keys; run `--repeats` (and `--repeats 50`). Ask for the VIA
     settings (actuation, release hysteresis, per-key overrides) and "Print status to HID Console"
     ranges of the affected keys. Check whether another key changed within a few ms of each case
     (crosstalk). Possible firmware cures, each with a cost: require the actuation point on two
     consecutive scans (about 1 ms latency at 1000 Hz), or a minimum time a key stays up/down
     (debounce in the key logic). Flash on Hybrid is nearly full (item 4).

## Pre-release tests of `d2d362c` (diagnostic `4fd5f99`, 2026-11-24, Hybrid ANSI, USB)

All passed: cold start (no drift, `miss` flat), 3-5 min typing (1000 Hz, `q_full=0`, `work_max`
<= 916 us), 8 keys held (`q_full=0`, `work_max` <= 946 us, USB loop 330-390 while held), scan rate
500 Hz and back (exact), host sleep and wake (1000 Hz, readings as before). `miss` grew only
between logs (VIA reconnects, EEPROM writes).

Release build (`0329054`, code identical to `d2d362c`, flashed as
`dmk_hhkb_hybrid_ansi_0329054.hfb` built from the owner's `HHKB800_FW_A048.hfb`), 2026-11-24:
- USB: full calibration (every key pressed 5 times, 60/60 saved), Key Tester sweep of all keys,
  even actuation depth, keys and L-Shift held for 30 s, Rapid Trigger checks: all correct.
- Bluetooth (battery, another computer): typing, long holds, sleep and wake by a key, back to
  USB on replug: all correct. This covers the battery scan path after `12ee6a7`/`e5e64ee`.
- The release build is in daily use.

Open observation (pre-existing, not from the calibration changes): for stretches of several
seconds R0 C0 rests at +55..+95 (390-429, base 335) instead of -30..+20, always together with scan
`raw` 846-849 us instead of 853-858 and `avg` 2-3 counts lower. Suspected: the USB interrupt
drifting relative to the TIM2 scan period (USB and TIM2 clocks are not locked), and R0 C0, read
first after the OpAmp switches on, reacting most. At 500 Hz R0 C0 rests at about +100 (longer
OpAmp-off gap): calibrate at the scan rate in use. +95 is about 4 % of L-Shift travel, so it only
matters with an actuation point below about 6 %. A cure is a discarded first sample in every scan
(about 8 us per scan); the owner prefers no scan time cost for now.

L-Shift calibration is not repeatable because of this: base 321 and 335 on diagnostic builds,
272 and 249 on the release build (its scan rhythm differs slightly), peak 2416-2514 in some
sessions and 2938 in another (pressed readings alternate between about 2550 and 2940). With the
default 75 % actuation L-Shift therefore actuates at 75-88 % of its true signal range instead of
75 %; rest noise stays at 3-6 %, far from actuation, so no false presses. The owner does not
notice it in normal use. Next step: the owner asks the upstream author to run the diagnostic
build on another board (`[REST]` prints the R0 C0 sample: 60 s idle, 2 min typing, L-Shift held
5 s). If the spread is similar there, try a fixed OpAmp settle time after it switches on, before
the first key (diagnostic builds with 15, 30 and 60 us; the scan has about 110-150 us of
headroom at 1000 Hz), pick the shortest that makes R0 C0 stable, then recalibrate all keys.
**2026-12-05:** the owner chose a fixed 30 us settle without the test series
(`HHKB_OPAMP_SETTLE_US`, see the top of this file); it awaits the hardware check.

## Mapping of matrix positions to keys (ANSI)

Rows R0-R3, columns C0-C14, as printed by `[CAL]` and `[EC]` (from the `row,col` labels in `via.json`):

| | C0 | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C8 | C9 | C10 | C11 | C12 | C13 | C14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 | L-Shift | Z | X | L-Opt | L-Cmd | F | Space | N | , | . | R-Cmd | M | / | R-Opt | R-Shift |
| R1 | Esc | 2 | 3 | 1 | 4 | 5 | 6 | 7 | 9 | 0 | - | 8 | = | ` | \ |
| R2 | Tab | W | E | Q | R | T | G | Y | I | O | P | U | [ | Delete | ] |
| R3 | Ctrl | S | D | A | C | V | B | H | K | L | ; | J | ' | Fn | Return |
