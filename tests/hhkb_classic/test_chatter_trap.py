"""Host checks for the chatter trap of HHKB_CHATTER_TRAP diagnostic builds (classic_matrix.c)."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from .test_hybrid_button import ROOT


def trap_source():
    source = (ROOT / 'keyboards/hhkb/modules/ec/classic_matrix.c').read_text()
    start = source.index('// Chatter trap (diagnostic builds)')
    defs = source[start:source.index('#endif', source.index('static void trap_store('))]
    start = source.index('static void trap_start(')
    funcs = source[start:source.index('#endif', source.index('void hhkb_trap_print_status(void)'))]
    return (defs + funcs).replace('#include "usb_descriptors.h"', '')


HARNESS = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define MATRIX_COLS 15
#define MATRIX_ROWS 4
#define HHKB_RT_PROFILES 3
#define RT_FULL_SCALE 1000
typedef uint16_t matrix_row_t;
typedef struct { bool rt_enabled; uint8_t bottom_dz; uint16_t act_pm, press_pm, release_pm, reset_pm; } rt_cfg_t;
typedef struct { uint16_t base, act_pm; uint32_t scale; int16_t ext; bool down, latched; } rt_key_t;
static rt_key_t s_rt_keys[MATRIX_COLS][MATRIX_ROWS];
static const uint16_t *ec_curve_lut;
static bool calibrating;
static bool hhkb_is_calibrating(void) { return calibrating; }
static void hhkb_get_scan_cfgs(rt_cfg_t c[HHKB_RT_PROFILES + 1], uint8_t lo[MATRIX_COLS], uint8_t hi[MATRIX_COLS]) {
    for (unsigned p = 0; p <= HHKB_RT_PROFILES; p++)
        c[p] = (rt_cfg_t){.rt_enabled = p != 0, .act_pm = 375, .press_pm = 75, .release_pm = p ? 50 : 100, .reset_pm = 50};
    memset(lo, 0, MATRIX_COLS);
    memset(hi, 0, MATRIX_COLS);
}
static char out[16384];
static size_t out_len, space = 127;
static size_t debug_console_space(void) { return space; }
static void debug_console_write(const char *b, size_t n) { memcpy(out + out_len, b, n); out_len += n; out[out_len] = 0; }
static void debug_console_printf(const char *fmt, ...) {
    va_list a; va_start(a, fmt); out_len += (size_t)vsnprintf(out + out_len, sizeof(out) - out_len, fmt, a); va_end(a);
}
'''

# One scan: key states and readings of R0 C2 (X); the other keys rest. Watched keys store their
# sample as scan_process does, then the matrix task runs hhkb_trap_post_scan.
DRIVER = r'''
static matrix_row_t rows[MATRIX_ROWS];
static unsigned scans;
static void scan(uint16_t raw, bool down, int16_t ext) {
    rt_key_t *k = &s_rt_keys[2][0];
    k->down = k->latched = down;
    k->ext = ext;
    if (down) rows[0] |= 1U << 2; else rows[0] &= ~(1U << 2);
    for (uint8_t c = 0; c < MATRIX_COLS; c++)
        for (uint8_t r = 0; r < MATRIX_ROWS; r++)
            if ((s_trap_watch[c] >> r) & 1U)
                trap_store((uint8_t)((c << 3 | r) + 1), c == 2 && r == 0 ? raw : 300, (uint16_t)(40 + (scans % 3)));
    hhkb_trap_post_scan(rows);
    scans++;
}
static void drain(void) { for (int i = 0; i < 3000; i++) hhkb_trap_poll(); }
static void init(void) {
    for (int c = 0; c < MATRIX_COLS; c++)
        for (int r = 0; r < MATRIX_ROWS; r++)
            s_rt_keys[c][r] = (rt_key_t){.base = 300, .scale = (1000u << 16) / 2000u};
}
'''


class ChatterTrapTest(unittest.TestCase):
    def run_c(self, body):
        code = HARNESS + trap_source() + DRIVER + body
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / 'test.c'
            c.write_text(code)
            exe = Path(tmp) / 'test'
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                            '-DHHKB_CHATTER_TRAP', str(c), '-o', str(exe)], check=True)
            return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout

    def test_press_dip_press_prints_samples_oldest_first(self):
        out = self.run_c(r'''
int main(void) {
    init();
    for (int i = 0; i < 6; i++) scan(310, false, 5);           // resting: not watched
    assert(!s_trap_watch[2]);
    for (int n = 1; !s_trap_watch[2]; n++) {                   // on its way down: watched once
        scan(700, false, 200);                                 // the sweep reaches column 2
        assert(n <= 5);
    }
    for (int i = 0; i < 2; i++) scan(1000 + i, false, 350);
    scan(1100, true, 400);                                     // press
    scan(800, false, 250);                                     // dip below the release point
    for (int i = 0; i < 12; i++) scan(1200 + i, true, 500);    // real press, then quiet
    assert(!s_trap_watch[2] && s_trap[0].state == TRAP_READY && s_trap_events == 1);
    drain();
    assert(s_trap[0].state == TRAP_FREE);
    fputs(out, stdout);
}
''')
        lines = out.splitlines()
        self.assertEqual(len(lines), 5, out)
        self.assertEqual(lines[0], '[CHAT] #1 R0 C2 classic base=300 range=2000 act=375pm(1050) '
                                   'rel=275pm(850) lost=0/0')
        values = (lines[1] + ' ' + lines[2]).replace('[CHAT] v', ' ').split()
        # From the scan after the watch started to the tenth quiet scan after the last change.
        self.assertEqual(values, ['1000', '1001', '1100*', '800'] + [f'{1200 + i}*' for i in range(11)])
        self.assertTrue(lines[3].startswith('[CHAT] t 4'), out)

    def test_single_press_prints_nothing(self):
        out = self.run_c(r'''
int main(void) {
    init();
    scan(700, false, 200);
    for (int i = 0; i < 3; i++) scan(1000, false, 350);
    for (int i = 0; i < 30; i++) scan(1500, true, 600);
    for (int i = 0; i < 30; i++) scan(320, false, 10);
    drain();
    assert(s_trap_events == 0 && s_trap_noslot == 0);
    for (int i = 0; i < HHKB_TRAP_SLOTS; i++) assert(s_trap[i].state == TRAP_FREE);
    fputs(out, stdout);
}
''')
        self.assertEqual(out, '')

    def test_busy_slots_are_counted_and_a_full_console_drops_the_event(self):
        self.run_c(r'''
int main(void) {
    init();
    rows[1] = 0x0F;                                 // four keys change in one scan, three slots
    hhkb_trap_post_scan(rows);
    assert(s_trap_noslot == 1);
    for (int i = 0; i < 12; i++) hhkb_trap_post_scan(rows);
    for (int i = 0; i < HHKB_TRAP_SLOTS; i++) assert(s_trap[i].state == TRAP_FREE);
    scan(1100, true, 400);
    scan(800, false, 250);
    for (int i = 0; i < 12; i++) scan(1200, true, 500);
    assert(s_trap_events == 1);
    space = 0;                                      // the host does not read the console
    drain();
    assert(s_trap_dropped == 1 && out_len == 0);
    for (int i = 0; i < HHKB_TRAP_SLOTS; i++) assert(s_trap[i].state == TRAP_FREE);
}
''')

    def test_calibration_stops_and_frees_watches(self):
        self.run_c(r'''
int main(void) {
    init();
    for (int n = 1; !s_trap_watch[2]; n++) { scan(700, false, 200); assert(n <= 5); }
    calibrating = true;
    scan(1100, true, 400);
    scan(800, false, 250);
    scan(1100, true, 400);
    assert(!s_trap_watch[2] && s_trap_events == 0);
    for (int i = 0; i < HHKB_TRAP_SLOTS; i++) assert(s_trap[i].state == TRAP_FREE);
}
''')


if __name__ == '__main__':
    unittest.main()
