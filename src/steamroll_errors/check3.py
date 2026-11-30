import contextlib
import io
import logging

from steamroll_errors import steamroll_errors


def ok(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)


print("callback sink:")
events = []  # type: ignore


@steamroll_errors([KeyError], on_swallow=events.append)
def f():
    1 / 0  # type: ignore
    for i in range(2):
        int("nope")
    return "done"


ok(f() == "done", "function still completes")
ok(
    [type(e.exception) for e in events] == [ZeroDivisionError, ValueError, ValueError],
    f"events {[type(e.exception).__name__ for e in events]}",
)
ok(events[0].function == "f" and events[0].line == "1 / 0", f"first event: {events[0]}")
ok(
    events[1].line == 'int("nope")' and events[1].lineno == events[0].lineno + 2,
    "nested line number is the inner statement",
)

print("explicit raise / propagated errors are not reported:")
events.clear()


@steamroll_errors([KeyError], on_swallow=events.append)
def g(kind):
    if kind == "raise":
        raise ValueError("explicit instance")  # regression: instance form must escape
    {}["k"]


for kind, exc in (("raise", ValueError), ("key", KeyError)):
    try:
        g(kind)
        ok(False, f"{kind}: nothing raised")
    except exc:
        ok(True, f"{kind}: {exc.__name__} escaped")
ok(events == [], "no events recorded")

print("stream sink:")
buf = io.StringIO()


@steamroll_errors(on_swallow=buf)
def h():
    [][0]
    None.x  # type: ignore


h()
lines = buf.getvalue().splitlines()
ok(len(lines) == 2 and "swallowed IndexError" in lines[0] and "None.x" in lines[1], "two lines")
print("   ", lines[0])

print("logger sink:")
records = []  # type: ignore


class Capture(logging.Handler):
    def emit(self, r):  # type: ignore
        records.append(r)


log = logging.getLogger("steamroll-check")
log.addHandler(Capture())
log.propagate = False


@steamroll_errors(on_swallow=log)
def k():
    int("x")


k()
ok(
    len(records) == 1
    and records[0].levelno == logging.WARNING
    and records[0].exc_info[0] is ValueError,
    "WARNING with exc_info",
)

print("sink that raises:")


def bad_sink(event):
    raise RuntimeError("sink broke")


@steamroll_errors(on_swallow=bad_sink)
def m():
    1 / 0  # type: ignore
    return "continued"


err = io.StringIO()
with contextlib.redirect_stderr(err):
    r = m()
ok(r == "continued", "function continues")
ok(
    "Exception ignored in on_swallow sink for m" in err.getvalue()
    and "sink broke" in err.getvalue(),
    "sink error printed to stderr",
)

print("no sink -> no reporting code:")


@steamroll_errors()
def n():
    1 / 0  # type: ignore


ok("__steamroll_report__" not in n.__code__.co_freevars, "no report freevar")
ok("__steamroll_report__" in k.__code__.co_freevars, "report freevar present when sink set")

print("invalid sink:")
try:
    steamroll_errors(on_swallow=42)  # type: ignore
    ok(False, "accepted 42")
except TypeError as e:
    ok(True, f"TypeError: {e}")
