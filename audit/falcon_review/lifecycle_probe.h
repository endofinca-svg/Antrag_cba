#ifndef FALCON_AUDIT_LIFECYCLE_PROBE_H
#define FALCON_AUDIT_LIFECYCLE_PROBE_H

/* Public control-flow metadata only. No key or workspace pointer is accepted. */
enum falcon_audit_phase {
    FALCON_AUDIT_K = 0,
    FALCON_AUDIT_B = 1,
    FALCON_AUDIT_S = 2,
    FALCON_AUDIT_V = 3
};

void falcon_audit_begin(unsigned logn, int iteration);
void falcon_audit_note(enum falcon_audit_phase phase, int public_result);
int falcon_audit_finish(void);

#endif
