import ast
import functools
import inspect
import sys
import textwrap
import types
from collections.abc import Callable, Iterable
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

# Names the rewritten function uses to reach the decorator's helpers. They are supplied as closure
# cells, so they never touch (or get shadowed by) the decorated function's module globals.
_PROPAGATE_NAME = "__steamroll_propagate__"  # tuple of exception types to always re-raise
_SWALLOW_NAME = "__steamroll_swallow__"  # Exception
_AS_INSTANCE_NAME = "__steamroll_as_instance__"  # turns `raise SomeError` into an instance
_CURRENT_NAME = "__steamroll_current__"  # sys.exception, for a bare `raise`
_FACTORY_NAME = "__steamroll_factory__"
_TARGET_NAME = "__steamroll_target__"
# A local variable of the rewritten function holding the exception its own `raise` statement is
# raising. Being a local, it is per call, so recursion and other decorated functions can't affect it.
_RAISING_NAME = "__steamroll_raising__"
# The name the swallowing handler binds the caught exception to.
_CAUGHT_NAME = "__steamroll_caught__"

# Statements that create a new scope. The statement itself is wrapped (its decorators and default
# values run at definition time), but its body belongs to a different function and is left alone.
_NEW_SCOPE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
# Scope declarations, not executable code, so they are never wrapped.
_DECLARATIONS = (ast.Global, ast.Nonlocal)


def _as_instance(exc: object) -> object:
    """Mirrors what `raise` does with its operand: an exception class is instantiated."""
    if isinstance(exc, type) and issubclass(exc, BaseException):
        return exc()
    return exc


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


def _wrap_in_try(body: list[ast.stmt], location: ast.stmt) -> ast.Try:
    """Builds:

        try:
            <body>
        except __steamroll_propagate__:
            raise
        except __steamroll_swallow__ as __steamroll_caught__:
            if __steamroll_caught__ is __steamroll_raising__:
                raise
    """
    reraise_explicit = ast.If(
        test=ast.Compare(_name(_CAUGHT_NAME), [ast.Is()], [_name(_RAISING_NAME)]),
        body=[ast.Raise()],
        orelse=[],
    )
    try_node = ast.Try(
        body=body,
        handlers=[
            ast.ExceptHandler(type=_name(_PROPAGATE_NAME), name=None, body=[ast.Raise()]),
            ast.ExceptHandler(type=_name(_SWALLOW_NAME), name=_CAUGHT_NAME, body=[reraise_explicit]),
        ],
        orelse=[],
        finalbody=[],
    )
    return ast.copy_location(try_node, location)


def _wrap_statements(stmts: list[ast.stmt]) -> list[ast.stmt]:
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
            wrapped.append(_wrap_in_try(_rewrite_raise(stmt), stmt))
            continue
        if not isinstance(stmt, _NEW_SCOPE):
            for field in ("body", "orelse", "finalbody"):
                block = getattr(stmt, field, None)
                if block:
                    setattr(stmt, field, _wrap_statements(block))
            for handler in getattr(stmt, "handlers", ()):  # try / try*
                handler.body = _wrap_statements(handler.body)
            for case in getattr(stmt, "cases", ()):  # match
                case.body = _wrap_statements(case.body)
        wrapped.append(_wrap_in_try([stmt], stmt))
    return wrapped


def _rewrite(func: Callable[P, R], errors_to_propagate: tuple[type[BaseException], ...]) -> Callable[P, R]:
    """Parses `func` once, wraps each of its statements in a try/except, and compiles the result into
    a new function that shares `func`'s globals, closure cells, and defaults."""
    code = func.__code__
    source = textwrap.dedent(inspect.getsource(func))
    tree = ast.parse(source)
    # Keep line numbers pointing at the original file so tracebacks stay meaningful.
    ast.increment_lineno(tree, code.co_firstlineno - 1)

    func_node = tree.body[0]
    if not isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise TypeError(f"steamroll_errors can only decorate a def, not {type(func_node).__name__}")
    # Without this, compiling the source would apply @steamroll_errors again, recursing forever.
    func_node.decorator_list = []
    # Compile under a placeholder name: inside the factory below, the def binds its name as a
    # factory local, which would turn a self-reference (e.g. recursion) into a closure variable
    # instead of the module global it really is. The real name is restored on the code object.
    func_node.name = _TARGET_NAME
    init_raising = ast.Assign(targets=[_name(_RAISING_NAME, ast.Store())], value=ast.Constant(None))
    func_node.body = [ast.copy_location(init_raising, func_node.body[0]), *_wrap_statements(func_node.body)]

    helpers = {
        _PROPAGATE_NAME: errors_to_propagate,
        _SWALLOW_NAME: Exception,
        _AS_INSTANCE_NAME: _as_instance,
        _CURRENT_NAME: sys.exception,
    }

    # Nest the function in a factory whose parameters are the original free variables plus the
    # helper names. That makes them free variables of the new function too, so they can be bound
    # to cells below instead of falling through to globals.
    param_names = [*code.co_freevars, *helpers]
    factory = ast.parse(f"def {_FACTORY_NAME}({', '.join(param_names)}): pass").body[0]
    assert isinstance(factory, ast.FunctionDef)
    factory.body = [func_node]
    module = ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[]))

    filename = inspect.getsourcefile(func) or code.co_filename
    module_code = compile(module, filename, "exec")
    factory_code = next(c for c in module_code.co_consts if isinstance(c, types.CodeType))
    new_code = next(
        c for c in factory_code.co_consts if isinstance(c, types.CodeType) and c.co_name == _TARGET_NAME
    ).replace(co_name=code.co_name, co_qualname=code.co_qualname)

    # Reuse the original cells so closures stay live, and add cells for the helpers.
    cells = dict(zip(code.co_freevars, func.__closure__ or ()))
    cells.update((name, types.CellType(value)) for name, value in helpers.items())
    closure = tuple(cells[name] for name in new_code.co_freevars)

    new_func = types.FunctionType(new_code, func.__globals__, func.__name__, func.__defaults__, closure)
    new_func.__kwdefaults__ = func.__kwdefaults__
    return functools.update_wrapper(new_func, func)


def steamroll_errors(errors_to_propagate: Iterable[type[BaseException]] = ()):
    """Decorator that runs every statement of the decorated function inside a try/except which
    swallows any `Exception` except:

    - those listed in `errors_to_propagate`, and
    - those raised by a `raise` statement written in the decorated function's own body.

    Only the decorated function's own statements are rewritten; functions it calls are not."""
    errors = tuple(errors_to_propagate)

    def steamroll_errors_middle(func: Callable[P, R]) -> Callable[P, R]:
        return _rewrite(func, errors)

    return steamroll_errors_middle
