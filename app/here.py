"""Which clinic and which person the current request belongs to.

Online, every request sets both. Work started by a request (writing a note, live text) inherits them, so it always
ends up in the right clinic. On one doctor's own computer neither is set.
"""
from contextvars import ContextVar

store = ContextVar("store", default=None)
user = ContextVar("user", default=None)  # {"id", "clinic_id", "login", "name", "role", "doctor_id"}


def me(key):
    return (user.get() or {}).get(key)


def desk():
    """Reception: may run the queue and take payments, but not read what doctors write."""
    return me("role") == "reception" or manager()


def manager():
    """An owner who is not a doctor: runs the clinic, but reads no prescriptions."""
    return me("role") == "owner" and not me("doctor_id")


def scope():
    """The doctor whose records this request may read. None means no such limit: on one doctor's own computer, and for the desk, which gets a cut-down view."""
    return None if not user.get() or desk() else me("doctor_id")
