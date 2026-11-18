"""One desktop service owns a project; OS locks release automatically on exit."""
import fcntl
import os


def acquire_project(directory):
    descriptor=os.open(directory/'.visualsync.lock',os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(descriptor)
        raise ValueError('This project is already open in another VisualSync window') from exc
    except Exception:
        os.close(descriptor); raise
    return descriptor


def release_project(descriptor):
    if descriptor is not None:
        os.close(descriptor)
