"""Stopping a search run: by its user, by its timeout, or by the app shutting down.

A source that works in a thread (JobSpy) cannot be cancelled from outside. It used to go on
after its timeout was reported and store jobs for a run that had already failed. Each run now
has a RunControl:

- `stop()` is the user's: the run asks no board again and keeps what it already fetched.
- `abandon()` is final: whoever waited for the run has given up, so it may not write any more.
  `committing()` and `abandon()` exclude each other, so a run is either stored or abandoned.

One search has one run at a time in this process (`running`), whichever trigger started it.
"""
import contextvars
import threading
import time
from contextlib import contextmanager
from typing import Callable, Optional


class RunAbandoned(Exception):
    """This run no longer owns its search: roll back and leave."""


class SearchAlreadyRunning(RuntimeError):
    def __init__(self):
        super().__init__("This search is already running")


class RunControl:
    def __init__(self, seconds: Optional[float] = None):
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._abandoned = False
        self._result = None
        self._on_stop: Optional[Callable] = None
        # Asking ends a little before the limit, so that what was fetched can still be stored.
        self._asking_until = time.monotonic() + seconds * 0.9 if seconds else None

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def ended(self) -> bool:
        """Stopped or given up: nothing further is worth asking for."""
        return self._abandoned or self.stopped

    @property
    def time_is_short(self) -> bool:
        return self._asking_until is not None and time.monotonic() >= self._asking_until

    def on_stop(self, callback: Callable) -> None:
        self._on_stop = callback
        if self.stopped:      # the request came from another thread, just before this
            callback()

    def stop(self) -> None:
        self._stop.set()
        if self._on_stop is not None:
            self._on_stop()

    def abandon(self) -> Optional[dict]:
        """Take the run away from its worker. Returns the result it had already stored, if any."""
        with self._lock:
            if self._result is None:
                self._abandoned = True
            return self._result

    def check(self) -> None:
        if self._abandoned:
            raise RunAbandoned()

    @contextmanager
    def committing(self, result: dict):
        """Around the run's commit: raises RunAbandoned instead when the run was given up."""
        with self._lock:
            self.check()
            yield
            self._result = result


_current: contextvars.ContextVar[Optional[RunControl]] = contextvars.ContextVar("jn_run_control", default=None)
_active: dict = {}         # search id -> RunControl
_stop_waiting: dict = {}   # search id -> the run id that is to stop as soon as it starts


def current() -> RunControl:
    """The control of the run this code works for (asyncio.to_thread carries it into the thread)."""
    return _current.get() or RunControl()


def active(search_id) -> Optional[RunControl]:
    return _active.get(str(search_id))


def stop_when_started(search_id, run_id) -> None:
    """Stop a run that is still queued behind another scrape."""
    _stop_waiting[str(search_id)] = str(run_id)


@contextmanager
def running(search_id, seconds: Optional[float] = None):
    """Hold the one run of this search; SearchAlreadyRunning when another trigger has it."""
    from backend.job_monitor import current_run_id
    key = str(search_id) if search_id is not None else None
    if key is not None and key in _active:
        raise SearchAlreadyRunning()
    control = RunControl(seconds)
    if key is not None:
        _active[key] = control
        # Another run (Run all, the schedule) may reach the search before the queued one does.
        # The stop names the queued one, so it stays until that run starts.
        if key in _stop_waiting and _stop_waiting[key] == current_run_id():
            del _stop_waiting[key]
            control.stop()
    token = _current.set(control)
    try:
        yield control
    finally:
        _current.reset(token)
        if key is not None:
            _active.pop(key, None)
