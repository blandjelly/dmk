"""Keyboard report queue in app_usb_tinyusb.c, exercised with the production functions.

- Bounded enqueue and full-state recovery when the host stops polling (adapted from
  aroum/dmk a64b546, test_usb_retry.py).
- Merging of waiting keyboard reports: one report goes out per completed transfer, so reports
  queued meanwhile are sent as the newest state they can be merged into, unless a key would
  change twice or the modifiers change.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest
from .test_hybrid_button import ROOT, function

HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define KEYBOARD_REPORT_ENQUEUE_TRIES 8
#define pdTRUE 1
#define pdMS_TO_TICKS(x) (x)
typedef struct {uint8_t ReportID, Modifier, Reserved, Keycodes[6];} USB_HID_KeyboardReport_TypeDef;
typedef struct {uint8_t report_id; USB_HID_KeyboardReport_TypeDef keyboard; uint16_t consumer;} queued_key_report_t;
static void *s_keyboard_queue=(void*)1,*s_usb_task_handle=(void*)2;
static USB_HID_KeyboardReport_TypeDef s_latest_keyboard_report={1,0,0,{4}};
static uint16_t s_latest_consumer=42;
static volatile bool s_resync_pending;
static unsigned depth,attempts,notifications,count,capacity=16,blocked;
static bool mounted=true,suspended,ready=true,refuse;
static queued_key_report_t queue[16];
/* What TinyUSB accepted: report id, modifiers, keys (first two slots) */
static struct {unsigned id,mod;uint8_t keys[6];uint16_t consumer;} out[32];
static unsigned sent;
#define taskENTER_CRITICAL() (++depth)
#define taskEXIT_CRITICAL() (--depth)
static bool tud_mounted(void){return mounted;}
static bool tud_suspended(void){return suspended;}
static bool tud_hid_ready(void){return ready;}
static bool keyboard_power_saving_enabled(void){return true;}
static void tud_remote_wakeup(void){}
static void xTaskNotifyGive(void *p){(void)p;++notifications;}
static unsigned uxQueueMessagesWaiting(void *p){(void)p;return count;}
static void xQueueReset(void *p){(void)p;assert(depth);count=0;}
static int xQueueSend(void *p,const queued_key_report_t *r,unsigned timeout){
 (void)p;++attempts;
 if(timeout){assert(!depth);if(blocked)return 0;}
 else assert(depth); /* Reset and recovery must not race queue producers. */
 if(count==capacity)return 0;queue[count++]=*r;return pdTRUE;
}
static int xQueuePeek(void *p,queued_key_report_t *r,unsigned timeout){
 (void)p;(void)timeout;if(!count)return 0;*r=queue[0];return 1;
}
static int xQueueReceive(void *p,queued_key_report_t *r,unsigned timeout){
 (void)p;(void)timeout;if(!count)return 0;*r=queue[0];
 memmove(queue,queue+1,(count-1)*sizeof queue[0]);--count;return 1;
}
static bool tud_hid_keyboard_report(unsigned id,unsigned mod,const uint8_t *keys){
 assert(!depth && id==1);if(refuse)return false;
 out[sent].id=1;out[sent].mod=mod;memcpy(out[sent].keys,keys,6);++sent;return true;
}
static bool tud_hid_report(unsigned id,const void *data,unsigned size){
 assert(!depth && id==2 && size==2);if(refuse)return false;
 out[sent].id=2;memcpy(&out[sent].consumer,data,2);++sent;return true;
}
'''

TESTS = r'''
/* Queue one keyboard report holding the given keys (0-terminated) and modifiers. */
static void kb(unsigned mod,uint8_t a,uint8_t b,uint8_t c){
 queued_key_report_t r={.report_id=1,.keyboard={1,(uint8_t)mod,0,{a,b,c}}};
 taskENTER_CRITICAL();xQueueSend(0,&r,0);taskEXIT_CRITICAL();
}
static void consumer(uint16_t usage){
 queued_key_report_t r={.report_id=2,.consumer=usage};
 taskENTER_CRITICAL();xQueueSend(0,&r,0);taskEXIT_CRITICAL();
}
static bool out_is(unsigned i,unsigned mod,uint8_t a,uint8_t b,uint8_t c){
 return out[i].id==1&&out[i].mod==mod&&out[i].keys[0]==a&&out[i].keys[1]==b&&out[i].keys[2]==c;
}
static void reset(void){
 count=0;sent=0;refuse=0;ready=1;mounted=1;suspended=0;s_staged.report_id=0;
 memset(&s_last_sent,0,sizeof s_last_sent);
}

static void stalled_host_and_resync(void){
 reset();capacity=2;
 queued_key_report_t event={.report_id=1};
 blocked=1;attempts=0;notifications=0;
 assert(!usb_enqueue_key_report(&event));
 assert(attempts==8 && s_resync_pending && notifications==1 && !depth);
 ready=false;usb_keyboard_flush();
 assert(!s_resync_pending && count==2 && !sent && !depth);
 ready=true;usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==2 && !count && !depth);
 assert(out_is(0,0,4,0,0) && out[1].id==2 && out[1].consumer==42);
 blocked=0;attempts=0;assert(usb_enqueue_key_report(&event));assert(attempts==1);
 mounted=false;attempts=0;assert(usb_enqueue_key_report(&event));assert(!attempts);
 capacity=16;
}

static void chord_merges_into_one_report(void){
 reset();
 kb(0,4,0,0);usb_keyboard_flush();            /* A: sent at once */
 assert(sent==1 && out_is(0,0,4,0,0));
 kb(0,4,5,0);kb(0,4,5,6);kb(0,4,5,6);         /* B, C pressed while A is in flight */
 usb_keyboard_flush();
 assert(sent==2 && out_is(1,0,4,5,6) && !count);
}

static void tap_during_backlog_is_kept(void){
 reset();
 kb(0,4,0,0);usb_keyboard_flush();            /* A down sent */
 kb(0,4,5,0);kb(0,4,0,0);                     /* B pressed and released while waiting */
 usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==3 && out_is(1,0,4,5,0) && out_is(2,0,4,0,0));
 kb(0,0,0,0);kb(0,4,0,0);                     /* A released and pressed again */
 usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==5 && out_is(3,0,0,0,0) && out_is(4,0,4,0,0));
}

static void release_and_other_press_merge(void){
 reset();
 kb(0,4,0,0);usb_keyboard_flush();
 kb(0,0,0,0);kb(0,0,5,0);                     /* trill: A up, B down */
 usb_keyboard_flush();
 assert(sent==2 && out_is(1,0,0,5,0));
}

static void modifier_changes_are_not_merged(void){
 reset();
 kb(0,4,0,0);usb_keyboard_flush();
 kb(2,4,0,0);kb(2,4,5,0);                     /* Shift down, then B */
 usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==3 && out_is(1,2,4,0,0) && out_is(2,2,4,5,0));
 kb(2,4,5,6);kb(0,4,5,6);                     /* C, then Shift up */
 usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==5 && out_is(3,2,4,5,6) && out_is(4,0,4,5,6));
}

static void consumer_report_keeps_order(void){
 reset();
 kb(0,4,0,0);usb_keyboard_flush();
 kb(0,4,5,0);consumer(0xe9);kb(0,4,5,6);
 usb_keyboard_flush();usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==4 && out_is(1,0,4,5,0) && out[2].id==2 && out[2].consumer==0xe9 && out_is(3,0,4,5,6));
}

static void refused_report_stays_staged(void){
 reset();
 kb(0,4,0,0);refuse=1;usb_keyboard_flush();
 assert(!sent && !count && s_staged.report_id==1);
 kb(0,4,5,0);refuse=0;usb_keyboard_flush();    /* merges with the staged one */
 assert(sent==1 && out_is(0,0,4,5,0));
}

static void not_ready_waits(void){
 reset();
 kb(0,4,0,0);ready=0;usb_keyboard_flush();
 assert(!sent && count==1 && !s_staged.report_id);
}

static void resync_drops_staged(void){
 reset();
 kb(0,7,0,0);refuse=1;usb_keyboard_flush();
 assert(s_staged.report_id==1);
 USB_HID_ResyncKeyboard();
 assert(!s_staged.report_id && count==2 && !depth);
 refuse=0;usb_keyboard_flush();usb_keyboard_flush();
 assert(sent==2 && out_is(0,0,4,0,0) && out[1].id==2);
}

int main(void){
 stalled_host_and_resync();
 chord_merges_into_one_report();
 tap_during_backlog_is_kept();
 release_and_other_press_merge();
 modifier_changes_are_not_merged();
 consumer_report_keeps_order();
 refused_report_stays_staged();
 not_ready_waits();
 resync_drops_staged();
 return 0;
}
'''


class UsbReportQueueTest(unittest.TestCase):
    def test_report_queue(self):
        source = (ROOT / 'dmk_core/drivers/app_usb_tinyusb.c').read_text()
        statics = (
            'static queued_key_report_t s_staged;\n'
            'static USB_HID_KeyboardReport_TypeDef s_last_sent;\n'
        )
        for line in statics.splitlines():
            self.assertIn(line, source)
        production = '\n'.join(function(source, x) for x in (
            'void USB_HID_ResyncKeyboard(', 'static bool report_has_key(',
            'static bool keyboard_reports_mergeable(', 'static void usb_keyboard_flush(',
            'static bool usb_enqueue_key_report('))
        harness = HARNESS + statics + production + TESTS
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'queue.c'
            src.write_text(harness)
            out = Path(tmp) / 'queue'
            subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', str(src), '-o', str(out)],
                           check=True)
            subprocess.run([str(out)], check=True)


if __name__ == '__main__':
    unittest.main()
