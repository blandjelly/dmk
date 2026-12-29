"""Host checks for the two-scan press confirmation of the HHKB scan (scan_report)."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from .test_hybrid_button import ROOT, function

EC = ROOT / 'keyboards/hhkb/modules/ec'

HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include "rapid_trigger.h"
#define MATRIX_COLS 15
#define MATRIX_ROWS 4
typedef uint16_t matrix_row_t;
typedef struct {
    matrix_row_t *matrix;
    const rt_cfg_t *cfgs;
    const uint16_t *curve;
    bool capture, capture_failed, is_calibrating, debug_topre;
} scan_ctx_t;
static rt_key_t s_rt_keys[MATRIX_COLS][MATRIX_ROWS];
static matrix_row_t s_scan_down[MATRIX_ROWS];
static bool battery;
static bool hhkb_hybrid_on_battery(void) { return battery; }
static uint8_t s_key_profile[MATRIX_COLS][MATRIX_ROWS];
static void hhkb_cal_accumulate_baseline(uint8_t c, uint8_t r, uint16_t v) { (void)c; (void)r; (void)v; }
static void hhkb_cal_record_peak(uint8_t c, uint8_t r, uint16_t v) { (void)c; (void)r; (void)v; }
static void hhkb_debug_feed_sample(uint8_t c, uint8_t r, uint16_t v, uint16_t n, bool d) {
    (void)c; (void)r; (void)v; (void)n; (void)d;
}
'''

# Key R1 C9, base 300, range 2000: actuation 375 pm = 1050, classic release 275 pm = 850.
DRIVER = r'''
#define COL 9
#define ROW 1
#define FAIL UINT16_MAX
static matrix_row_t rows[MATRIX_ROWS];
static rt_cfg_t cfg;
static void init(bool rt) {
    cfg = (rt_cfg_t){.rt_enabled = rt, .act_pm = 375, .press_pm = 75, .release_pm = rt ? 50 : 100, .reset_pm = 50};
    rt_key_set_range(&s_rt_keys[COL][ROW], 300, 2300);
    rt_key_reset(&s_rt_keys[COL][ROW]);
    s_scan_down[ROW] = 0x0005; // two other keys of the row are held
    scan_report(rows);
    rows[ROW] = 0x0005;
}
static bool scan(uint16_t raw) {
    matrix_row_t before = rows[ROW];
    scan_ctx_t ctx = {.matrix = s_scan_down, .cfgs = &cfg};
    scan_process(&ctx, COL, ROW, raw);
    bool changed = scan_report(rows);
    assert(changed == (rows[ROW] != before));
    assert((rows[ROW] & ~(1U << COL)) == 0x0005);
    return (rows[ROW] >> COL) & 1U;
}
'''


class PressConfirmTest(unittest.TestCase):
    def run_c(self, body):
        source = (EC / 'classic_matrix.c').read_text()
        scan = function(source, 'static void scan_process(') + '\n'
        scan += function(source, 'static bool scan_report(')
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'test.c'
            c.write_text(HARNESS + scan + DRIVER + body)
            exe = Path(tmp) / 'test'
            subprocess.run(['cc', '-std=gnu11', '-DHHKB_HYBRID', '-Wall', '-Wextra', '-Werror', f'-I{EC}', f'-I{ROOT / "dmk_core/include"}',
                            str(c), str(EC / 'rapid_trigger.c'), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_one_scan_jump_before_a_press_is_not_reported(self):
        # The shapes of the owner's 500 Hz captures: down for one scan, up for 1, 5 or 9 scans.
        self.run_c(r'''
int main(void) {
    for (int rt = 0; rt < 2; rt++) {
        for (int up = 1; up <= 9; up += 4) {
            init(rt);
            assert(!scan(310) && !scan(700));
            assert(!scan(1200));                        // jump past the actuation point
            for (int i = 0; i < up; i++) assert(!scan(800));
            assert(!scan(1300) && scan(1600) && scan(2200)); // the real press, reported once
        }
    }
}
''')

    def test_press_is_one_scan_later_and_release_is_immediate(self):
        self.run_c(r'''
int main(void) {
    init(false);
    assert(!scan(1100) && scan(1100));
    assert(scan(900));                                  // above the release point: still down
    assert(!scan(840));                                 // released in the same scan
    init(true);
    assert(!scan(1100) && scan(1500) && !scan(1390));   // Rapid Trigger release (50 pm)
    assert(!scan(1545) && scan(1600));                  // and press again (75 pm)
}
''')

    def test_battery_scans_report_a_press_at_once(self):
        self.run_c(r'''
int main(void) {
    init(false);
    battery = true;
    assert(scan(1100) && !scan(840));
}
''')

    def test_usb_wake_probe_scans_twice(self):
        # One probe scan cannot see a press that needs two scans; battery probes stay single.
        source = (EC / 'matrix.c').read_text()
        probe = source[source.index('matrix_row_t probe['):]
        probe = ' '.join(probe[:probe.index('for (unsigned row')].split())
        self.assertEqual(probe.count('hhkb_matrix_scan_raw(probe);'), 2)
        self.assertIn('if (!battery) hhkb_matrix_scan_raw(probe);', probe)


if __name__ == '__main__':
    unittest.main()
