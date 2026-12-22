"""Write simple code, and all database requests get grouped by themselves.

    def page(user):
        return [name_of(friend) for friend in friends_of(user)]

Run like this, it asks the database once for the friends and then once for every name. `run` makes it
two questions. The function is started, and every unknown answer is replaced by a hole. The function
goes on with the holes until it cannot, and meanwhile everything it asks for is written down. Then
all of that is fetched at once, and the function starts again from the top, with real answers this
time. It ends when there are no holes left.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from typing import Any, NamedTuple

MOST_HOLES = 10_000  # in one round. Whoever needs more takes another round.


class Blocked(BaseException):
    """The function needs an answer that is not there yet. Not an Exception, so that a normal
    `except Exception` in the function does not catch it."""


class Hole:
    """Stands for an answer that is not there yet. It can be stored, returned and passed on. What you
    compute from it is a hole again, and text that contains one carries an invisible mark. Only a
    question like `if hole:` cannot go on."""

    __slots__ = ()

    def __init__(self) -> None:
        run = _now.get()
        if run:
            run.holes += 1
            if run.holes > MOST_HOLES:  # `while x is not None: x = parent(x)` never ends with holes
                raise Blocked

    @property
    def __class__(self):  # isinstance() looks here
        raise Blocked


def _hole(*_: object, **__: object) -> Hole:
    return Hole()


def _blocked(*_: object, **__: object) -> None:
    raise Blocked


MARK = "\ue5b7"  # a character that no alphabet uses


def _text(*_: object) -> str:
    return MARK


def _open(key: object) -> bool:
    """Is a part of this key still unknown?"""
    if type(key) is tuple:
        return any(map(_open, key))
    return type(key) is Hole or (type(key) is str and MARK in key)


_PASS_ON = "getattr getitem call add radd sub rsub mul rmul truediv rtruediv floordiv rfloordiv mod rmod pow rpow neg pos abs and rand or ror xor rxor lshift rshift lt le gt ge eq ne round"  # fmt: skip
_STOP = "bool iter next len contains hash int float index bytes enter exit await setitem delitem setattr delattr"  # fmt: skip
for _names, _does in ((_PASS_ON, _hole), (_STOP, _blocked), ("str repr format", _text)):
    for _name in _names.split():
        setattr(Hole, f"__{_name}__", _does)


class _Run:
    def __init__(self) -> None:
        self.known: dict[tuple[Source, Hashable], Any] = {}
        self.wanted: dict[Source, dict[Hashable, None]] = {}  # a dict keeps the order
        self.holes = 0


_now: ContextVar[_Run | None] = ContextVar("autobatch", default=None)


class Source:
    """Something that can answer many questions at once. `fetch` gets a list of keys and returns a
    dict with the answers. A key without an answer raises a KeyError where it was asked."""

    def __init__(self, name: str, fetch: Callable[[list], Mapping], most: int = 1000) -> None:
        self.name, self.fetch, self.most = name, fetch, most

    def __call__(self, key: Hashable) -> Any:
        run = _now.get()
        if run is None:  # without `run`, this is a normal function that asks for one thing
            return self.fetch([key])[key]
        if _open(key):
            return Hole()
        if (self, key) not in run.known:
            run.wanted.setdefault(self, {})[key] = None
            return Hole()
        found, value = run.known[self, key]
        if not found:
            raise KeyError(key)
        return value


def each(function: Callable, items: Iterable) -> list:
    """Like [function(x) for x in items]. If one item has to wait, the others still go on, so they
    can all ask at the same time."""
    run, results = _now.get(), []
    if run is None:
        return [function(x) for x in items]
    for item in items:
        holes = run.holes
        try:
            results.append(function(item))
        except Blocked:
            results.append(Hole())
        except Exception:
            if run.holes == holes:
                raise
            results.append(Hole())
    return results


class Report(NamedTuple):
    value: Any
    rounds: int  # how often it had to wait for the database
    queries: int
    answers: int
    asked: list[dict[str, int]]  # for each round, how many keys went to which source


def run(function: Callable, *args: Any, threads: bool = False) -> Any:
    return report(function, *args, threads=threads).value


def report(function: Callable, *args: Any, threads: bool = False) -> Report:
    """Runs the function until it finishes without a single hole. Only that last time counts, so the
    result is the same as without batching. This needs a function that always does the same with the
    same answers, and that changes nothing outside.

    With `threads`, the sources of a round are asked at the same time."""
    state, rounds, queries = _Run(), [], 0
    token = _now.set(state)
    try:
        while True:
            state.wanted, state.holes, value = {}, 0, None
            try:
                value = function(*args)
            except Blocked:
                pass
            except Exception:
                if not state.holes:
                    raise  # a real one. With holes around, it may come from a hole.
            if not state.holes:
                return Report(value, len(rounds), queries, len(state.known), rounds)
            if not state.wanted:
                raise RuntimeError("the function waits for something it never asks for")
            jobs = []
            for source, wanted in state.wanted.items():
                keys = list(wanted)
                jobs += [
                    (source, keys[i : i + source.most]) for i in range(0, len(keys), source.most)
                ]
            queries += len(jobs)
            rounds.append({s.name: len(k) for s, k in state.wanted.items()})
            if threads and len(jobs) > 1:
                with ThreadPoolExecutor(len(jobs)) as pool:
                    answers = list(pool.map(lambda job: job[0].fetch(job[1]), jobs))
            else:
                answers = [source.fetch(keys) for source, keys in jobs]
            for (source, keys), found in zip(jobs, answers):
                for key in keys:
                    state.known[source, key] = (key in found, found.get(key))
    finally:
        _now.reset(token)
