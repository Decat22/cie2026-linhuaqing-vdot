/* User-mode QEMU already enables the vector state. Test programs report
 * failures via main's return code. Never access mstatus or print timings. */
#include "../../../sw/include/xs_vdot.h"
#define xs_enable_vector() ((void)0)
#define printf(...) ((void)0)
