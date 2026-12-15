/*
 * Public API event observer for the original Falcon test caller.
 * This module does not read, hash, copy, or locate cryptographic data.
 */
#include <stdio.h>
#include <stdlib.h>

#include "lifecycle_probe.h"

struct public_event {
    enum falcon_audit_phase phase;
    int public_result;
};

static struct public_event events[4];
static unsigned event_count;
static unsigned selected_windows;
static int active;
static int invalid;

void
falcon_audit_begin(unsigned logn, int iteration)
{
    if (active) {
        invalid = 1;
    }
    active = (logn == 9 && iteration == 0);
    if (active) {
        selected_windows ++;
        if (selected_windows != 1) {
            invalid = 1;
            active = 0;
        }
    }
}

void
falcon_audit_note(enum falcon_audit_phase phase, int public_result)
{
    int expected;

    if (!active) {
        return;
    }
    /* B follows get_logn(), whose successful result here is 9, not 0. */
    expected = (phase == FALCON_AUDIT_B) ? 9 : 0;
    if (event_count >= 4 || (unsigned)phase != event_count
        || public_result != expected)
    {
        invalid = 1;
        active = 0;
        return;
    }
    events[event_count].phase = phase;
    events[event_count].public_result = public_result;
    event_count ++;
    if (phase == FALCON_AUDIT_V) {
        active = 0;
    }
}

int
falcon_audit_finish(void)
{
    static const char *const phases[] = { "K", "B", "S", "V" };
    static const char *const operations[] = {
        "falcon_keygen_make", "falcon_get_logn",
        "falcon_sign_dyn", "falcon_verify"
    };
    const char *path;
    FILE *out;
    unsigned i;
    int failed;

    /* No formatting, allocation, or file operation occurs in K/B/S/V. */
    if (invalid || active || event_count != 4 || selected_windows != 1) {
        fprintf(stderr, "Falcon public-event audit: incomplete or invalid event sequence\n");
        return 1;
    }
    path = getenv("FALCON_AUDIT_EVENTS_PATH");
    if (path == NULL || *path == '\0') {
        fprintf(stderr, "Falcon public-event audit: missing output path\n");
        return 1;
    }
    out = fopen(path, "wx");
    if (out == NULL) {
        fprintf(stderr, "Falcon public-event audit: cannot create new event log\n");
        return 1;
    }
    failed = 0;
    for (i = 0; i < event_count; i ++) {
        if (fprintf(out,
            "{\"phase\":\"%s\",\"logn\":9,\"iteration\":0,"
            "\"preceding_operation\":\"%s\",\"public_result\":%d,"
            "\"public_check_passed\":true,\"content_observation\":\"not_checked\"}\n",
            phases[events[i].phase], operations[events[i].phase],
            events[i].public_result) < 0)
        {
            failed = 1;
            break;
        }
    }
    if (fclose(out) != 0) {
        failed = 1;
    }
    return failed;
}
