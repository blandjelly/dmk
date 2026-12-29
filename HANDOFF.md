# Handoff: HHKB scan, calibration and key registration

State on 2026-12-29, branch `claude/trusting-hypatia-bd8j39` (blandjelly/dmk), which contains
`claude/kind-feynman-lsy5td` and `feat/hhkb-per-key-rt`; not merged into `main`.
Hardware: the owner's **HHKB Hybrid ANSI** (AHUX01), USB, VIA in Chrome, Windows. The owner makes the
`.hfb` from our `.bin` and the stock `HHKB800_FW_A048.hfb`.
This file keeps only what further work needs. The full history (logs, captures, refuted ideas) is
in `git show 47d11ec:HANDOFF.md`.

**The owner's priority is reliable key registration.** 500 Hz is acceptable if it is stable; a
properly working 1000 Hz would be best.

## Next: results of the press confirmation test

The owner has `dmk_hhkb_hybrid_ansi_pressconfirm_47d11ec.bin` (version `26.12.29-47d11ec`, GCC 16.2,
62184 B, SHA-256 `d1803feb393e5f60dc2b56a3a646fdc6b4f79f6d739870912f8c304ef3893650`) and will send
the results in a new chat. Not tested on hardware when this was written.

**What it changes** (`scan_report` in `classic_matrix.c`): on USB power a press is reported only when
two scans in a row see the key down; a release is reported at once. Battery scans (11 ms apart)
still report a press from one scan. The USB sleep probe in `matrix.c` scans twice for this reason.

**What the owner was asked to do:** 500 Hz, ADC oversampling on, travel curve off, actuation 1.5 mm,
release hysteresis 0.4 mm, Debug switches off; recalibrate all keys (new compiler); then

1. a Wireshark/USBPcap capture of about 10 minutes of normal typing, RT off, 4000+ presses;
2. a separate capture of 1-2 minutes with RT on (press 0.3 mm, release 0.2 mm);
3. a short check of Bluetooth, sleep and wake by a key, and settings kept after a replug (first
   GCC 16.2 build without the chatter trap on hardware).

**How to read a capture:** `python3 tools/hhkb/usb_report_gaps.py --repeats FILE.pcapng`. A double
activation is a row whose first press and gap are short (first press one scan, up to about 10 ms;
gap mostly one scan, up to 18 ms seen). Deliberate double letters keep the first press for 60 ms or
more and the key up for 24 ms or more. Also look for any press shorter than 8 ms. Captures contain
everything typed: do not print the text.

**Reference:** 0.27-0.29 % of presses without the fix, so 11-13 cases per 4000-4800 presses.

| Result | Next step |
| --- | --- |
| 0 cases, RT off | Fix confirmed; keep GCC 16.2; go to "1000 Hz" below |
| Presses of exactly 2 scans remain | The jump lasts longer than one scan: raise the confirmation or look for the cause |
| RT off clean, RT on not | A one-scan jump *up* of a held key gives a release and a new press, which the fix does not cover: confirm releases in RT mode too (one more scan of release latency) |
| Lost keys, lag, Bluetooth or sleep faults | Compare with `0410826` built with GCC 13.2 (the owner's last good build) to separate compiler and change |

Cleanup once the fix is confirmed: remove `HHKB_CHATTER_TRAP` and its test (see "Tried"); consider
500 Hz as the default scan rate.

## Double activations: what is known

- Shape, from the captures at 500 Hz: a press of exactly one scan, the key up for one scan (11 of 13;
  otherwise 5 and 9 scans), then the real press. Never on release. Different keys, no link to other
  held or changing keys. So the reading jumps past the actuation point for one scan on the way
  down, by more than the hysteresis (100 permille of the range). **The cause is unknown.**
- Capture `test_final` (`0410826`, 500 Hz, 4x oversampling, RT off): 13 of 4815 presses (0.27 %).
  Without oversampling 0.28 % at 500 Hz and 0.29 % at 1000 Hz (about 1000 presses each). Neither
  oversampling nor the scan rate helps.
- More with slow typing or a 1.0 mm actuation point (0.76 %); 1.5-1.8 % with RT on at 1000 Hz (RT
  needs a smaller jump). A bottom rebound is ruled out.
- On `test_final` the confirmation removes 13 of 13 and loses nothing (shortest real press 12 ms).
  Confirming releases instead would remove 11.

## 1000 Hz

Worth another look if the fix holds. Time to detect a press, average / worst: 500 Hz 3 / 4 ms with
the confirmation, 1000 Hz 1.5 / 2 ms (without it 1 / 2 ms and 0.5 / 1 ms).

**Problem: CPU time.** The scan (priority 3) takes about 880 us of each 1 ms on hardware; the key and
USB tasks (priority 2) share the rest. At 1000 Hz reports are at least 4 ms apart, mostly 6 ms, and
a chord of 3+ keys takes 20.6 ms on average. At 500 Hz a report follows every scan (96 % of burst
gaps are 2 ms) and a chord takes 11.4 ms. Today 500 Hz is the faster setting.

**Goal:** about 700 us on hardware (estimate), so that the key and USB tasks run in every period.
Emulated scan of `47d11ec` (Hybrid ANSI): 746 us; 906 us with 4x oversampling.

- Fixed cost: strobe, settle and ADC, about 335 us for 60 keys.
- Discharge between keys: about 395 us, of which 240 us is the required minimum (4 us per key) and
  155 us is key logic that takes longer than that (about 6 us per key on hardware). This is the
  main thing to cut: `scan_process` and `rt_update_curve`.
- The 30 us busy wait for the OpAmp (`HHKB_OPAMP_SETTLE_US`): switch the OpAmp on from TIM2 CC2
  (unused) 30 us before the scan, or drop it; the owner agrees to dropping it.
- Shorten the report path (scan -> key task -> USB task), e.g. let the key task hand the report to
  TinyUSB. Merging of waiting reports (`usb_keyboard_flush`) already works.
- 4x oversampling does not fit at 1000 Hz (the firmware bypasses it there) and is not needed for
  double activations.
- Open question: if the one-scan jump lasts more than 1 ms, it covers two scans at 1000 Hz and the
  confirmation does not stop it. Check with a capture first.
- Measure with a `HHKB_SCAN_DIAGNOSTICS` build (`raw`, `work_max`, `usb`) or the "Polling Rate
  Monitor" switch of any build (`usb_loop`), and with captures of chords. **Warning sign:** at about
  990 us per scan the USB loop falls to 20-100 Hz, VIA shows stale keys and the keyboard stops
  responding.

## Findings to keep in mind

- **Readings depend on scan timing**: on the time since the previous key's release and on how long
  the OpAmp was off. Recalibrate after a change of compiler, scan rate, oversampling or per-key
  code. Keep the code path equally long for resting keys (`e5e64ee`), and do extra work after the
  scan, on whole rows if possible (a per-key confirmation cost 19 us per scan).
- R0 C0 (L-Shift) is read first and reacts most: its calibration varies (base 249-335, peak
  2416-2938), and it rests about 100 counts higher at 500 Hz than at 1000 Hz. The owner does not
  notice it.
- The EC Matrix Stream shifts resting readings by about +95 counts and makes the scan overrun 1 ms.
  Judge readings with it off (`[REST]` in diagnostic builds).
- Calibration: the peak phase scans at 500 Hz when the rate is 1000 Hz, because its scans take about
  990 us; the OpAmp-off gap is kept as in normal scans (`s_opamp_gap_ticks`).
- `scan_emu.py` runs 10-30 % faster than hardware. It covers `hhkb_matrix_scan_raw` only: add
  anything that runs after the scan by hand.
- The console buffer holds 128 B (256 B in diagnostic builds) and drops messages that do not fit.
  Never format text repeatedly or wait for the console in the USB task.
- Matrix task stack (1024 B): about 976 B used at worst (calibration with `[CAL]` output). An
  overflow resets the keyboard; keep `printf` off this path or enlarge the stack.
- Cold settings/storage code is built with LTO (`keyboards/hhkb/modules/ec/module.cmake`). Do not add
  `usb_descriptors.c` without upstream's `296fccc` (its weak stubs were inlined).
- Without the travel curve VIA's millimetres are fractions of the signal range: 4 mm = 1000 permille.

## Tried, do not repeat

| Change | Result |
| --- | --- |
| Chatter trap (`HHKB_CHATTER_TRAP`, `6e231d8`) | Keyboard almost unresponsive on hardware. From the code: up to 1000 formatting attempts (about 1 ms of CPU each) per event when nobody reads the console, plus 31-49 us after each scan. No traces were obtained |
| Fixed 6 us release-to-strobe gap with interrupts off (`4fc7182`, reverted) | Key logic takes about 6 us, so many keys overran: scan 895 us, USB loop 110 Hz |
| Calibration peak phase at 1000 Hz (`457f147`) | Scans of about 990 us starved the USB task |
| 4x oversampling, larger bottom dead zone, other actuation points | No fewer double activations |

## Open items

1. **Calibration sometimes misses keys** (59/60) that Key Tester shows pressed. "Print status to HID
   Console" lists them (`[CAL] missing:`). Suspects: VIA's status label is not live; a key touched
   during the 16-scan baseline capture right after Start gets too high a baseline and never passes
   the threshold (+150 counts). Possible fix: delay or lengthen the capture.
2. **Not tested on hardware:** Classic and JIS builds of everything since `main`.
3. **RAM is the tight limit** with GCC 16.2: Hybrid JIS has 56 B free (sizes in `CLAUDE.md`).
4. Pull requests to upstream: see `UPSTREAM_DEV_ANALYSIS.md`.

## Mapping of matrix positions to keys (ANSI)

Rows R0-R3, columns C0-C14, as printed by `[CAL]` and `[EC]` (from the `row,col` labels in `via.json`):

| | C0 | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C8 | C9 | C10 | C11 | C12 | C13 | C14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 | L-Shift | Z | X | L-Opt | L-Cmd | F | Space | N | , | . | R-Cmd | M | / | R-Opt | R-Shift |
| R1 | Esc | 2 | 3 | 1 | 4 | 5 | 6 | 7 | 9 | 0 | - | 8 | = | ` | \ |
| R2 | Tab | W | E | Q | R | T | G | Y | I | O | P | U | [ | Delete | ] |
| R3 | Ctrl | S | D | A | C | V | B | H | K | L | ; | J | ' | Fn | Return |
