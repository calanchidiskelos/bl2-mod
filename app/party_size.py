"""Publish just the local host identities approved for the experimental fifth seat.

The SDK game thread is the sole writer. The worker reads one immutable value
and still verifies all player identities and listen-server authority itself.
"""

_host = None


def authorize(identity):
    global _host
    if identity is not None and (type(identity) is not tuple or len(identity)!=3
            or any(type(v) is not int or v<=0 for v in identity)):
        raise ValueError("Identità della lobby non valida.")
    _host = identity


def valid_host_size(pc,world,gri,count):
    return type(count) is int and (2<=count<=4 or count==5 and _host==(pc,world,gri))
