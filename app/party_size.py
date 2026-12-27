"""Publish just the local host identities approved for experimental extra seats.

The SDK game thread is the sole writer. The worker reads one immutable value
and still verifies all player identities and listen-server authority itself.
"""

_host = None


def authorize(identity, capacity=5):
    global _host
    if type(capacity) is not int or capacity not in (5,6):
        raise ValueError("Capienza della lobby non valida.")
    if identity is not None and (type(identity) is not tuple or len(identity)!=3
            or any(type(v) is not int or v<=0 for v in identity)):
        raise ValueError("Identità della lobby non valida.")
    _host = (identity,capacity) if identity is not None else None


def valid_host_size(pc,world,gri,count):
    grant = _host
    return type(count) is int and (2<=count<=4 or grant is not None
                                    and grant[0]==(pc,world,gri) and 5<=count<=grant[1])
