"""Resource limits the Worker applies to itself at startup.

The Server passes the limit through ``RAMUNE_WORKER_MEM_LIMIT`` (bytes);
the Worker calls :func:`apply_from_env` before importing ``idapro`` so
the IDA kernel is constrained from its very first allocation.

``RLIMIT_DATA`` is used instead of ``RLIMIT_AS``: since Linux 4.7 it
counts heap (``brk``) and private writable mappings, but not shared
libraries, file mappings or reserved-but-inaccessible address space —
which IDA and glibc malloc arenas create in large amounts, making an
address-space cap far larger than actual memory use.  ``RLIMIT_RSS`` is
not enforced by Linux at all.

The limit is per process: children spawned from the Worker inherit the
same cap, but each has its own budget.

.. note:: Imported by the worker — must stay compatible with Python 3.10.
"""

from __future__ import annotations

import os

ENV_MEM_LIMIT = "RAMUNE_WORKER_MEM_LIMIT"


def apply_memory_limit(limit: int) -> int:
    """Cap ``RLIMIT_DATA`` (soft and hard) at *limit* bytes.

    The hard limit is lowered too, so code run inside the Worker
    (e.g. ``execute_python``) cannot raise it back.  An existing lower
    hard limit is kept.  Returns the effective limit.
    """
    import resource

    _, hard = resource.getrlimit(resource.RLIMIT_DATA)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
    return limit


def apply_from_env() -> int:
    """Apply the memory limit from the environment; 0 = unlimited."""
    raw = os.environ.get(ENV_MEM_LIMIT, "")
    limit = int(raw) if raw else 0
    if limit <= 0:
        return 0
    return apply_memory_limit(limit)
