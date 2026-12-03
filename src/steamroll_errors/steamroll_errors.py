import ast
import functools
import inspect
import linecache
import logging
import sys
import textwrap
import traceback
import types
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, ParamSpec, Protocol, TypeVar, overload

P = ParamSpec("P")
R = TypeVar("R")


@dataclass(frozen=True, slots=True)
class SteamrolledErrorLog:
    exception: Exception
    function: str  # qualified name of the decorated function
    filename: str
    lineno: int  # line of the statement whose wrapper swallowed the error

    @property
    def line(self) -> str:
        """Source text of the statement's first line."""
        return linecache.getline(self.filename, self.lineno).strip()

    def __str__(self) -> str:
        return (
            f"{self.filename}:{self.lineno} in {self.function}: "
            f"swallowed {self.exception!r}  |  {self.line}"
        )


class SupportsWrite(Protocol):
    def write(self, s: str, /) -> object: ...


# Names the rewritten function uses to reach the decorator's helpers. They are supplied as closure
# cells, so they never touch (or get shadowed by) the decorated function's module globals.
_PROPAGATE_NAME = "__steamroll_propagate__"  # tuple of exception types to always re-raise
_SWALLOW_NAME = "__steamroll_swallow__"  # Exception
_AS_INSTANCE_NAME = "__steamroll_as_instance__"  # turns `raise SomeError` into an instance
_CURRENT_NAME = "__steamroll_current__"  # sys.exception, for a bare `raise`
_REPORT_NAME = "__steamroll_report__"  # report(exc, lineno); only present when on_steamroll is set
_FACTORY_NAME = "__steamroll_factory__"
_TARGET_NAME = "__steamroll_target__"
# A local variable of the rewritten function holding the exception its own `raise` statement is
# raising. Being a local, it is per call, so recursion and other decorated functions can't affect
# it.
_RAISING_NAME = "__steamroll_raising__"
# The name the swallowing handler binds the caught exception to.
_CAUGHT_NAME = "__steamroll_caught__"

# Statements that create a new scope. The statement itself is wrapped (its decorators and default
# values run at definition time), but its body belongs to a different function and is left alone.
_NEW_SCOPE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
# Scope declarations, not executable code, so they are never wrapped.
_DECLARATIONS = (ast.Global, ast.Nonlocal)


def _as_instance(exc: object) -> object:
    """Mirrors what `raise` does with its operand: an exception class is instantiated, and anything
    else (normally an exception instance) is returned unchanged."""
    if isinstance(exc, type) and issubclass(exc, BaseException):
        return exc()
    return exc


def _make_sink(
    on_steamroll: Callable[[SteamrolledErrorLog], object]
    | logging.Logger
    | logging.LoggerAdapter
    | SupportsWrite,
) -> Callable[[SteamrolledErrorLog], object]:
    """Turns any accepted `on_steamroll` value into a plain `event -> None` callable."""
    if isinstance(on_steamroll, (logging.Logger, logging.LoggerAdapter)):
        logger = on_steamroll
        return lambda event: logger.warning("%s", event, exc_info=event.exception)
    if callable(on_steamroll):
        return on_steamroll
    write = getattr(on_steamroll, "write", None)
    if callable(write):
        flush = getattr(on_steamroll, "flush", None)

        def to_stream(event: SteamrolledErrorLog) -> None:
            write(f"{event}\n")
            if callable(flush):
                flush()

        return to_stream
    raise TypeError(
        "on_steamroll must be a callable, a logging.Logger, or a writable text stream, "
        f"not {type(on_steamroll).__name__}"
    )


def _make_reporter(
    sink: Callable[[SteamrolledErrorLog], object], function: str, filename: str
) -> Callable[[Exception, int], None]:
    def report(exc: Exception, lineno: int) -> None:
        try:
            sink(SteamrolledErrorLog(exc, function, filename, lineno))
        except Exception as sink_error:
            # The sink failing must not change the decorated function's control flow: escaping here
            # would make the enclosing wrappers steamroll (and report) it again. Report it the way
            # Python reports other errors it can't raise, e.g. those from __del__.
            print(f"Exception ignored in on_steamroll sink for {function}:", file=sys.stderr)
            traceback.print_exception(sink_error, file=sys.stderr)

    return report


def _name(id: str, ctx: ast.expr_context | None = None) -> ast.Name:
    return ast.Name(id, ctx or ast.Load())


def _rewrite_raise(stmt: ast.Raise) -> list[ast.stmt]:
    """Records the exception a `raise` statement is about to raise in the `__steamroll_raising__`
    local, so the enclosing try/except wrappers recognise it and let it through:

        raise X from Y   ->   __steamroll_raising__ = __steamroll_as_instance__(X)
                              raise __steamroll_raising__ from Y
        raise            ->   __steamroll_raising__ = __steamroll_current__()
                              raise
    """
    if stmt.exc is None:
        value: ast.expr = ast.Call(_name(_CURRENT_NAME), [], [])
        new_raise = stmt
    else:
        value = ast.Call(_name(_AS_INSTANCE_NAME), [stmt.exc], [])
        new_raise = ast.Raise(exc=_name(_RAISING_NAME), cause=stmt.cause)
    record = ast.Assign(targets=[_name(_RAISING_NAME, ast.Store())], value=value)
    return [ast.copy_location(record, stmt), ast.copy_location(new_raise, stmt)]


def _wrap_in_try(body: list[ast.stmt], location: ast.stmt, report: bool) -> ast.Try:
    """Builds:

    try:
        <body>
    except __steamroll_propagate__:
        raise
    except __steamroll_swallow__ as __steamroll_caught__:
        if __steamroll_caught__ is __steamroll_raising__:
            raise
        __steamroll_report__(__steamroll_caught__, <lineno>)   # only when `report`
    """
    reraise_explicit = ast.If(
        test=ast.Compare(_name(_CAUGHT_NAME), [ast.Is()], [_name(_RAISING_NAME)]),
        body=[ast.Raise()],
        orelse=[],
    )
    swallow_body: list[ast.stmt] = [reraise_explicit]
    if report:
        call = ast.Call(
            _name(_REPORT_NAME), [_name(_CAUGHT_NAME), ast.Constant(location.lineno)], []
        )
        swallow_body.append(ast.Expr(call))
    try_node = ast.Try(
        body=body,
        handlers=[
            ast.ExceptHandler(type=_name(_PROPAGATE_NAME), name=None, body=[ast.Raise()]),
            ast.ExceptHandler(type=_name(_SWALLOW_NAME), name=_CAUGHT_NAME, body=swallow_body),
        ],
        orelse=[],
        finalbody=[],
    )
    return ast.copy_location(try_node, location)


def _wrap_statements(stmts: list[ast.stmt], report: bool) -> list[ast.stmt]:
    """Wraps every statement in `stmts` in a try/except, recursing into nested blocks (`if`, `for`,
    `while`, `with`, `try`, `match`, ...) so that each inner statement is wrapped too.

    Only statements written in the decorated function's own body are touched. Calls to other
    functions are expressions inside these statements: the called function's code is never
    rewritten, and anything it raises is swallowed at the call site like any other error."""
    wrapped: list[ast.stmt] = []
    for stmt in stmts:
        if isinstance(stmt, _DECLARATIONS):
            wrapped.append(stmt)
            continue
        if isinstance(stmt, ast.Raise):
            wrapped.append(_wrap_in_try(_rewrite_raise(stmt), stmt, report))
            continue
        if not isinstance(stmt, _NEW_SCOPE):
            for field in ("body", "orelse", "finalbody"):
                block = getattr(stmt, field, None)
                if block:
                    setattr(stmt, field, _wrap_statements(block, report))
            for handler in getattr(stmt, "handlers", ()):  # try / try*
                handler.body = _wrap_statements(handler.body, report)
            for case in getattr(stmt, "cases", ()):  # match
                case.body = _wrap_statements(case.body, report)
        wrapped.append(_wrap_in_try([stmt], stmt, report))
    return wrapped


def _rewrite(
    func: Callable[P, R],
    errors_to_propagate: tuple[type[BaseException], ...],
    sink: Callable[[SteamrolledErrorLog], object] | None,
) -> Callable[P, R]:
    """Parses `func` once, wraps each of its statements in a try/except, and compiles the result
    into a new function that shares `func`'s globals, closure cells, and defaults."""
    if not hasattr(func, "__code__"):
        raise TypeError(
            f"steamroll_errors can only decorate def statements but a {type(func)} was "
            "provided instead."
            "\n\nTIP: Be sure to use @steamroll_errors as your innermost decorator! "
            "(directly before your 'def' statement)."
        )
    code = func.__code__
    source = textwrap.dedent(inspect.getsource(func))
    tree = ast.parse(source)
    # Keep line numbers pointing at the original file so tracebacks stay meaningful.
    ast.increment_lineno(tree, code.co_firstlineno - 1)

    func_node = tree.body[0]
    if not isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise TypeError(
            f"steamroll_errors can only decorate def statements, not {type(func_node).__name__}."
        )
    # Without this, compiling the source would apply @steamroll_errors again, recursing forever.
    func_node.decorator_list = []
    # Compile under a placeholder name: inside the factory below, the def binds its name as a
    # factory local, which would turn a self-reference (e.g. recursion) into a closure variable
    # instead of the module global it really is. The real name is restored on the code object.
    func_node.name = _TARGET_NAME
    init_raising = ast.Assign(targets=[_name(_RAISING_NAME, ast.Store())], value=ast.Constant(None))
    func_node.body = [
        ast.copy_location(init_raising, func_node.body[0]),
        *_wrap_statements(func_node.body, report=sink is not None),
    ]

    filename = inspect.getsourcefile(func) or code.co_filename
    helpers: dict[str, Any] = {
        _PROPAGATE_NAME: errors_to_propagate,
        _SWALLOW_NAME: Exception,
        _AS_INSTANCE_NAME: _as_instance,
        _CURRENT_NAME: sys.exception,
    }
    if sink is not None:
        helpers[_REPORT_NAME] = _make_reporter(sink, func.__qualname__, filename)

    # Nest the function in a factory whose parameters are the original free variables plus the
    # helper names. That makes them free variables of the new function too, so they can be bound
    # to cells below instead of falling through to globals.
    param_names = [*code.co_freevars, *helpers]
    factory = ast.parse(f"def {_FACTORY_NAME}({', '.join(param_names)}): pass").body[0]
    assert isinstance(factory, ast.FunctionDef)
    factory.body = [func_node]
    module = ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[]))

    module_code = compile(module, filename, "exec")
    factory_code = next(c for c in module_code.co_consts if isinstance(c, types.CodeType))
    new_code = next(
        c
        for c in factory_code.co_consts
        if isinstance(c, types.CodeType) and c.co_name == _TARGET_NAME
    ).replace(co_name=code.co_name, co_qualname=code.co_qualname)

    # Reuse the original cells so closures stay live, and add cells for the helpers.
    cells = dict(zip(code.co_freevars, func.__closure__ or ()))
    cells.update((name, types.CellType(value)) for name, value in helpers.items())
    closure = tuple(cells[name] for name in new_code.co_freevars)

    new_func = types.FunctionType(
        new_code, func.__globals__, func.__name__, func.__defaults__, closure
    )
    new_func.__kwdefaults__ = func.__kwdefaults__
    return functools.update_wrapper(new_func, func)


@overload
def steamroll_errors(errors_to_propagate: Callable[P, R], /) -> Callable[P, R]: ...
@overload
def steamroll_errors(
    errors_to_propagate: Iterable[type[BaseException]] = (),
    *,
    on_steamroll: Callable[[SteamrolledErrorLog], object]
    | logging.Logger
    | logging.LoggerAdapter
    | SupportsWrite
    | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]: ...
def steamroll_errors(
    errors_to_propagate: Iterable[type[BaseException]] | Callable[P, R] = (),
    *,
    on_steamroll: Callable[[SteamrolledErrorLog], object]
    | logging.Logger
    | logging.LoggerAdapter
    | SupportsWrite
    | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]] | Callable[P, R]:
    """Decorator that runs every statement of the decorated function inside a try/except which
    steamrolls any `Exception` except:

    - those listed in `errors_to_propagate`, and
    - those raised by a `raise` statement written in the decorated function's own body.

    Only the decorated function's own statements are rewritten; functions it calls are not.

    `on_steamroll` receives a `SteamrolledErrorLog` for every steamrolled error. It may be:

    - a callable, called with the `SteamrolledErrorLog` as its sole input;
    - a `logging.Logger` (or `LoggerAdapter`), logged at WARNING with the traceback attached;
    - a writable text stream (`sys.stderr`, an open file, `io.StringIO`, ...), one line per event;
    - `None` (default): nothing is reported, and no reporting code is generated.

    Do not place this decorator around other decorators on the same function.
    `@steamroll_errors` should appear directly before your `def` statement."""
    if callable(errors_to_propagate):
        return _rewrite(errors_to_propagate, (), None)
    errors = tuple(errors_to_propagate)
    sink = None if on_steamroll is None else _make_sink(on_steamroll)

    def steamroll_errors_middle(func: Callable[P, R]) -> Callable[P, R]:
        return _rewrite(func, errors, sink)

    return steamroll_errors_middle
