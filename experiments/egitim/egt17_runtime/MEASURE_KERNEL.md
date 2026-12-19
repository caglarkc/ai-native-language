# EGT-17 capacity launcher — CPU candidate

The fixed worker reads one hash-pinned request, rechecks the archived strict
EGT-07 proof, current task status, active independent manifest/lease/profile,
installed lock and separately pinned launcher sources. The model is loaded
locally only after revalidation. The existing watchdog owns and reaps its child
process group; worker output is discarded and only a bounded numeric receipt
is read. This records one fresh-process local load and generation, not a reload or ETA.

The task status and independently accepted source proof must be authenticated by
the manager; hashes do not prove approval. The active EGT-17 lease is separate
from the archived EGT-07 source lease. EGT-07 is currently blocked. No live
capacity measurement or resource authorization is claimed by these CPU tests.
Tests patch admission for a benign child; they do not run CUDA or load weights.

The request explicitly supplies close_reserve_seconds. The active manifest's
raw lock hash must match the approved profile; archived input identities remain
bound to the archived proof. The parent checks
full phase plus reserve; the worker and post-phase check one second plus reserve.
