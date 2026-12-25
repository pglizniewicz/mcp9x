/*
 * instwait.h - what /install concludes from the result that the worker of
 * the daemon it started writes into the memory shared with the supervisor
 * (PLAN.md 3.2). The code is plain C and is tested on the host.
 */
#ifndef MCP9X_INSTWAIT_H
#define MCP9X_INSTWAIT_H

#include "types.h"

/* listen_state of struct Shared: the progress of the net thread of the
   worker in opening its port. The supervisor sets SH_LISTEN_NONE before
   it starts a worker. */
#define SH_LISTEN_NONE   0      /* no result yet */
#define SH_LISTEN_BUSY   1      /* the port is in use; the worker tries again */
#define SH_LISTEN_OPEN   2      /* the worker listens */
#define SH_LISTEN_FAILED 3      /* the worker has given up; listen_error has its error */
#define SH_LISTEN_LATER  4      /* the machine does not have the Bind address;
                                   listen_error has the error; the worker tries
                                   again until it listens, is stopped, or gets
                                   another error of bind(), with which it ends */

/* The two Winsock errors that /install names in words. */
#define INST_WSAEADDRINUSE    10048UL
#define INST_WSAEADDRNOTAVAIL 10049UL

/* What /install does next. The values from INST_OK on are its exit
   statuses (PLAN.md 3.2); 1 and 2 are exits before the daemon is started. */
#define INST_WAIT        (-1)   /* no result yet: keep waiting */
#define INST_OK          0      /* the daemon listens */
#define INST_NO_RESULT   3      /* no result in time, or the daemon ended without one */
#define INST_BAD_ADDRESS 4      /* the Bind address is not an address of this
                                   machine (INST_WSAEADDRNOTAVAIL) */
#define INST_PORT_IN_USE 5      /* another program has the port
                                   (INST_WSAEADDRINUSE) */
#define INST_WINSOCK     6      /* the worker gave up with another Winsock error */

/* state and error are the two fields of struct Shared, read in this
   order. ended is nonzero when the supervisor that /install started has
   ended. A result in the fields takes precedence over the end of the
   supervisor and over the limit. SH_LISTEN_LATER is a result like
   SH_LISTEN_FAILED: /install does not wait for an address that may come.
   For INST_BAD_ADDRESS and INST_PORT_IN_USE the Winsock error is the
   constant that the comment of the value names; for INST_WINSOCK it is
   the argument error, which is not 0 then. */
int inst_verdict(u32 state, u32 error, int ended, u32 elapsed_ms, u32 limit_ms);

/* The seconds that a worker has left for a port in use, rounded up, for
   the status window; 0 when the time is over. busy_ms is how long the state
   SH_LISTEN_BUSY has been seen, and retry_ms is how long a worker tries. */
u32 inst_seconds_left(u32 busy_ms, u32 retry_ms);

#endif
