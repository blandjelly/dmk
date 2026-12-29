# Handoff: HHKB scan rate and calibration work

State at the end of the session of 2026-12-15, branch `claude/kind-feynman-lsy5td` (blandjelly/dmk):
three commits on top of `feat/hhkb-per-key-rt` (`ab3d235`), not merged there yet.
Hardware: the owner's **HHKB Hybrid ANSI** (AHUX01), USB, VIA in Chrome. The owner flashes `.hfb`
files built from the stock `HHKB800_FW_A048.hfb` plus our STM32 `.bin` (`tools/hhkb/patch_hybrid_hfb.py`
or `tools/hhkb/hhkb.html`). Built files live in `build/` (ignored by git); rebuild them as needed.

## Session of 2026-12-29: press confirmation (branch `claude/trusting-hypatia-bd8j39`)

- **The chatter trap build `6e231d8` made the keyboard unusable on hardware**; do not flash it. It was
  responsive at first; delays came after calibration, reopening the HID Console and "Print status",
  and it hardly reacted once VIA was closed. Reading of the code and emulation (not measured):
  `hhkb_trap_poll` formats a whole line (about 1 ms of CPU) before it checks for room in the 128 B
  console, up to 1000 times per event when nobody reads the console. `hhkb_trap_post_scan` also
  costs 31-49 us per scan, which the +13 us figure below leaves out. At 1000 Hz this leaves the USB
  task almost no CPU. The trap is no longer needed; it can be removed.
- **4x oversampling does not cure double activations.** Capture `test_final` (`0410826`, 500 Hz,
  oversampling on, RT off): 13 of 4815 presses (0.27 %; 0.28 % without oversampling). Every one starts
  with a press of exactly one scan; the key is then up for 1 scan (11 cases), 5 or 9 scans. None on
  release, no tie to one key or to other held keys. Shortest real press: 12 ms. USB is fine (96 % of
  burst gaps 2 ms).
- **Fix:** `scan_report` in `classic_matrix.c` reports a press only when two scans in a row see the
  key down (USB power only; battery scans are 11 ms apart). On that capture it removes 13 of 13 and
  loses no real press; confirming releases instead would remove 11. Cost: one scan period per press.
  It works on whole rows after the scan; a per-key version cost 19 us per scan. Emulated Hybrid ANSI
  scan 746 us (755 before), 906 us with oversampling. The USB sleep probe scans twice, since one
  scan cannot report a press. Test: `tests/hhkb_classic/test_press_confirm.py`. The cause of the
  one-scan jumps is still unknown. With RT on, a one-scan jump *up* of a held key still gives a
  release and a new press.
- **Next:** the owner flashes this build (first GCC 16.2 build without the trap: recalibrate, check
  Bluetooth, sleep/wake, saved settings) and repeats the 500 Hz capture (3000+ presses), then one
  with RT on. If good, 1000 Hz (item 8) is worth another look: the confirmation costs 1 ms there
  against 2 ms at 500 Hz, if one-scan jumps do not last two scans at 1000 Hz.

## Chatter trap on hardware (2026-12-15; failed, see above)

Goal: see the ADC samples of a key that changes state twice within a few scans (open item 7)
before choosing a fix. The USB captures cannot show more (see "Results of the 2026-12-15 session").

**Build:** Hybrid ANSI with `HHKB_CHATTER_TRAP`, commit `6e231d8`, GCC 16.2. The owner received
`dmk_hhkb_hybrid_ansi_chattertrap_6e231d8.bin` (64120 B, version stamp `26.12.15-6e231d8`,
SHA-256 `fecbd9c9608036f2f049a941682226ece84039391328dcceb26821ae543e052a`; 1416 B flash and
24 B RAM free). To rebuild (the version stamp carries the build date):

```bash
tools/hhkb/get_arm_gcc.sh
./build_all.sh -b hhkb --mcu stm32l072 -d "HHKB_HYBRID,HHKB_CHATTER_TRAP" -c
```

**Procedure for the owner:**

1. Make the `.hfb` from the `.bin` and the stock `HHKB800_FW_A048.hfb` (`hhkb.html`, or
   `patch_hybrid_hfb.py --layout ansi`), flash it, connect over USB.
2. **Calibrate all keys again.** The compiler changed from GCC 13.2 to 16.2 and the trap adds a
   little work per key: the emulated scan grew from 743 us (`0410826`, GCC 13.2) to 755 us (GCC 16.2)
   and 768 us (with the trap); release to strobe 5.88 -> 6.08 -> 6.36 us per key. Readings shift
   with this timing. "Print status to HID Console" should report 60/60.
3. Settings as in the earlier tests: 1000 Hz, ADC oversampling off, travel curve off, actuation
   1.5 mm, release hysteresis 0.4 mm, EC Matrix Stream **off** (it shifts readings and fills the
   console).
4. Open VIA's HID Console. Type normally for 3-5 minutes with Rapid Trigger off, partly slowly
   (slow typing gave the most double activations). Then Rapid Trigger on (press 0.3 mm,
   release 0.2 mm), chords and trills for about a minute, X among them.
5. Press "Print status to HID Console" (HHKB Settings -> Debug): the trap adds the line
   `[CHAT] trap on: events=N lost: no slot=A console=B`.
6. Save all `[CHAT]` lines to a file, noting which part was RT off and which RT on. Optional: a
   Wireshark capture in parallel; `usb_report_gaps.py --repeats` then shows the same events on the
   host side, and their count against `events=` shows whether the trap missed some.

**What the trap does** (`classic_matrix.c`, after the scan in `hhkb_trap_post_scan` from `matrix.c`):

- Watches up to 3 keys at once. A key gets a watch when it changes state without one, or when an
  unpressed key (classic mode, or RT not yet armed) reads 10 % of its range or more (3 columns are
  checked after each scan, so every key once per 5 scans). Calibration and battery mode stop it.
- For each watched key it keeps the last 24 samples (one per scan) and, with each sample, the time
  from the previous row's release (or the column switch) to this row's release, in TIM2 ticks of
  0.25 us, capped at 255. A longer previous key step or an interrupt before the strobe shows there;
  between the C57 release and the ADC sample interrupts are off on USB.
- A watch ends after 10 scans without a change. If the key changed state twice or more, the trace
  is printed from the USB task, one line per loop when the console has room. A trace that waits
  for 1000 loops is dropped (`console=`); a change while all 3 slots are busy counts `no slot=`.
- Output of one event:

  ```
  [CHAT] #1 R2 C2 classic base=300 range=2500 act=375pm(1237) rel=275pm(987) lost=0/0
  [CHAT] v 310 520 940 1180 1250* 1010* 960 1300* 1500* 1600* 1610* 1612*
  [CHAT] v ...
  [CHAT] t 44 44 44 44 44 44 44 44 44 44 44 44
  [CHAT] t ...
  ```

  (illustration, not a real log). `v`: raw ADC samples, oldest first; `*`: pressed after that
  sample; `x`: no valid sample. `t`: the times of the same samples. The header has the key's
  calibration and its thresholds in permille of the range and, without the travel curve, in ADC
  counts. With RT on it reads `RT base=.. range=.. act=..pm(..) press=..pm release=..pm`. `lost`
  is `no slot/console` so far.

**How to read the traces and what follows from them:**

- One or two samples jump by more than the hysteresis (classic: 100 pm, about 250 counts on a
  2500-count range; RT release 0.2 mm = 50 pm) and come back, and their `t` is clearly longer than
  the key's other `t` values: the jump comes from timing. Fix without latency: make the time before
  each strobe constant (interrupts off from the discharge wait on, or the processing of the
  previous key bounded).
- Jumps with normal `t`, at random levels: electrical noise. Jumps always at the same level on the
  way down: the signal itself is not monotonic there (the key's mechanics). Fix for both: a state
  change needs two consecutive scans that agree (1 scan of latency), or a release shortly after a
  press must last some scans. Both cost flash (Hybrid JIS has about 3.4 KB with GCC 16).
- Samples alternating between two levels every other scan (as L-Shift pressed, about 2550 and
  2940, see "Open observation" below): an interaction of the TIM2 scan period with USB interrupts.
- No events while the parallel capture shows repeats: check the `lost` counters; the trap's own
  timing (13 us more per scan) may also change how often it happens.

The trap is for diagnosis only; do not combine it with `HHKB_SCAN_DIAGNOSTICS` (no RAM). Host test:
`tests/hhkb_classic/test_chatter_trap.py`.

## Results of the 2026-12-15 session

### Changes (branch `claude/kind-feynman-lsy5td`)

- `487fe48`: the EC stream keeps one byte per key for the last reported reading (`raw >> 4`,
  threshold about 40 counts as before): 60 B RAM on ANSI, 75 B on JIS. Needed for GCC 16 on Hybrid
  JIS (it overflowed RAM by 8 B).
- `c9d9ab1`: HHKB builds use **GCC 16.2** (binutils 2.47, newlib 4.6). No Arm or xPack build of
  GCC 16 exists, so `tools/hhkb/get_arm_gcc.sh` fetches pinned Arch Linux packages (SHA-256 checked)
  into `~/.cache/dmk/arm-gcc-16.2.0`; `build_all.sh` picks that location for HHKB and warns about an
  older GCC; CI (`build_test.yml`, HHKB jobs only) runs the script. Linux x86_64 only.
  Free flash / free RAM, Hybrid ANSI and Hybrid JIS:

  | GCC | Hybrid ANSI | Hybrid JIS |
  | --- | --- | --- |
  | 13.2 (Ubuntu, CI before) | 80 B / 408 B | 16 B / 48 B |
  | 14.2 (xPack) | 1364 B / 384 B | 1300 B / 24 B |
  | 15.2 (xPack) | 1060 B / 376 B | 948 B / 8 B |
  | 16.2 (Arch), with `487fe48` | 3432 B / 416 B | 3416 B / 64 B |

  Classic with GCC 16.2: ANSI 14664 B / 672 B, JIS 14448 B / 184 B. GCC 16 keeps about 48 B more
  code in RAM (`hhkb_matrix_scan_raw`, `rt_update_curve`); the emulated scan is 12 us longer
  (743.1 -> 754.9 us). Recalibrate after switching compilers.
- `6e231d8`: the chatter trap above (only with `HHKB_CHATTER_TRAP`; release builds are
  byte-identical to the builds before it apart from the version stamp).
- Tests: `bash tests/run_all_tests.sh` passes (69 Python tests, 4 new).

### Hardware check of `0410826` (report merging, 30 us OpAmp settle)

- The owner's `dmk_hhkb_hybrid_ansi_0410826.bin` is byte-identical to `0410826` built with
  Ubuntu GCC 13.2 (later commits on the branch change docs, tools and tests only).
- L-Shift after one calibration: base 285, peak 2900, inside the earlier spread (base 249-335,
  peak 2416-2938): inconclusive. The owner finds it minor and agrees to drop the 30 us settle if
  that helps the scan budget.

### USB captures, series 3 and 4 (2026-12-15)

Owner's settings: 1000 Hz unless named, ADC oversampling off, travel curve off, actuation 1.5 mm,
release hysteresis 0.4 mm, the same for every key, custom calibration 60/60. Without the travel
curve VIA's millimetres are fractions of the signal range (4 mm = 1000 pm): actuation at 375 pm,
release at 275 pm. Rapid Trigger: press 0.3 mm (75 pm), release 0.2 mm (50 pm), bottom dead zone
0.5 mm unless named. Double activations: `--repeats`, cases where the first press and the gap
both lasted 10 ms or less, per press.

| Capture | Settings | Reports | Shortest gap | 2+ changes/report | Presses/s | Double activations |
| --- | --- | --- | --- | --- | --- | --- |
| accord1000rt | RT on | 2548 | 4.00 ms | 10.1 % | 23 | 1.48 % (21; X 10 of 118) |
| test3_accord1000RT_deadzone1mm | RT on, bottom dead zone 1.0 mm | 3081 | 3.99 ms | 11.0 % | 25 | 1.84 % (32) |
| accord1000 | RT off | 2632 | 3.96 ms | 12.7 % | 19-23 | 0 % |
| test2_accord500 | RT off, 500 Hz | 2538 | 1.00 ms | 13.2 % | 19-23 | 0.07 % |
| typing1000 | RT off | 2056 | 3.93 ms | 1.5 % | 10.3 | 0.29 % (3) |
| test2_typing500 | RT off, 500 Hz | 2112 | 1.00 ms | 0.4 % | 4.9 | 0.28 % (3) |
| test4_typing1000_1mm | RT off, actuation 1.0 mm | 2362 | 4.00 ms | 0.7 % | 4.7 | 0.76 % (9) |

**Report rate:** worse than before the report merging. At 1000 Hz no gap is shorter than 3.9 ms
(before 1.8-3 ms) and the most common gap inside bursts is 6 ms (`accord1000`: 627 x 6 ms,
114 x 5 ms, 48 x 4 ms). Chords still go out at about 0.85 reports per key change; bursts of 11-12
changes took 9-11 reports and 64-71 ms. At 500 Hz a report follows each scan (96.6 % of burst gaps
are 2 ms) and a chord of 3+ changes reaches the host in 11.4 ms on average against 20.6 ms at
1000 Hz. So the merging works and the limit at 1000 Hz is CPU time: the scan (about 880 us on
hardware, including the 30 us busy OpAmp settle) leaves the key and USB tasks too little.
**Today 500 Hz delivers chords about twice as fast as 1000 Hz**; the owner may use 500 Hz until
this is fixed (open item 8).

**Double activations:** the bottom-rebound idea is refuted. A higher actuation point (1.0 mm) and
a larger bottom dead zone (1.0 mm) did not reduce them; slow typing raised them. At 500 Hz the false
press and the gap last **one scan** each (E 2 ms / 2 ms; R changed state four times, 1-2 ms apart);
the 6 ms / 6 ms seen at 1000 Hz was only the report-rate limit. No neighbouring key changed at the
same time. The scan rate makes no difference (0.28 % at 500 Hz, 0.29 % at 1000 Hz), so removing
the OpAmp settle will probably not cure it. Reading: near the actuation point a key's reading
jumps for one scan by more than the hysteresis and comes back. A slow key spends longer near the
threshold, hence more cases; RT needs a smaller jump, hence 5-6 times more. Candidates: timing
(an interrupt or a longer key step before the strobe), noise, or alternating readings as seen on
L-Shift. The chatter trap is meant to tell these apart.

## Hardware test of the report merging and the OpAmp settle (2026-12-05, results above)

The owner was to flash the new Hybrid ANSI build and check, in this order:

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

### Changes of the 2026-12-05 session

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
4. **Flash on Hybrid builds.** With GCC 13.2 Hybrid ANSI had 80 B free and Hybrid JIS 16 B. Since
   2026-12-15 HHKB builds use GCC 16.2: Hybrid ANSI 3432 B, Hybrid JIS 3416 B free; RAM is now the
   tighter limit (Hybrid JIS 64 B free, Hybrid ANSI 416 B). Check all four variants after a change.
5. Not tested on hardware: Classic and JIS builds of these changes. Battery (Bluetooth) mode
   passed on 2026-11-24 with the release build of `0329054` (see below).
6. The scan budget at 1000 Hz had about 200-250 us left on Hybrid ANSI before the 30 us OpAmp
   settle (`0410826`) and GCC 16 (+12 us emulated); see item 8 for what that leaves the other
   tasks. The EC stream and heavy console output still push the rate below 1000 Hz; that is
   expected for a debug feature.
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
   - **2026-12-15:** captures of the release build `0410826` (table in "Results of the 2026-12-15
     session"): 0.28-0.29 % of presses in normal typing with RT off, 0.76 % with slow typing at
     1.0 mm actuation, 1.5-1.8 % with RT on, about 0 % in fast chords. At 500 Hz the false press
     and the gap last one scan each, so the reading jumps for one scan near the actuation point;
     a bottom rebound is ruled out, and no neighbour changes at the same time. Owner's settings:
     actuation 1.5 mm (375 pm, curve off), hysteresis 0.4 mm (100 pm), RT press 0.3 mm / release
     0.2 mm, no per-key overrides. Next: the chatter trap build (top of this file); choose the
     fix from its traces.
8. **Report rate at 1000 Hz is limited by CPU time** (2026-12-15 captures of `0410826`): at least
   about 4 ms between reports, mostly 6 ms; a chord takes about 20.6 ms against 11.4 ms at 500 Hz,
   where a report follows every scan. The report merging works (at 500 Hz). Ideas, none tried:
   - Switch the OpAmp on from a second TIM2 compare channel (CC2, unused) about 30 us before the
     scan instead of waiting busily at its start: the other tasks get those 30 us back each scan
     while L-Shift keeps a fixed settle time. Or drop the settle (the owner agrees if it helps).
   - Shorten the report path (scan -> key task -> USB task), e.g. let the key task hand the
     report to TinyUSB directly. Measure first: Debug flag "Polling Rate Monitor" (`[RATE]`
     `usb_loop`, any build) and `work_max` of a `HHKB_SCAN_DIAGNOSTICS` build.
   - Until then 500 Hz is the better setting for the owner.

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
