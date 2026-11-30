from steamroll_errors.steamroll_errors import steamroll_errors


def expect(exc_type, fn, *a):
    try:
        r = fn(*a)
    except exc_type as e:
        print(f"  OK  {fn.__name__}: {exc_type.__name__} escaped ({e!r})")
    else:
        print(f"  FAIL {fn.__name__}: returned {r!r}")


print("explicit raises escape:")


@steamroll_errors()
def top_level():
    1 / 0  # type: ignore
    raise ValueError("top")


expect(ValueError, top_level)


@steamroll_errors()
def nested_blocks(x):
    for i in range(3):
        if i == x:
            with open(__file__):
                raise RuntimeError(f"nested {i}")


expect(RuntimeError, nested_blocks, 2)


@steamroll_errors()
def class_form():
    raise KeyError


expect(KeyError, class_form)


@steamroll_errors()
def chained():
    try:
        raise IndexError
    except IndexError as e:
        raise TypeError("chained") from e


def chk():
    try:
        chained()
    except TypeError as e:
        return type(e.__cause__).__name__


print("  cause:", chk())


@steamroll_errors()
def bare_reraise():
    try:
        raise ValueError("x")
    except ValueError:
        raise


expect(ValueError, bare_reraise)


@steamroll_errors()
def own_handler():
    out = []
    try:
        raise ValueError
    except ValueError:
        out.append("handled own raise")
    {}["implicit"]  # still swallowed
    out.append("continued")
    return out


print("  own_handler:", own_handler())

print(
    "called functions are NOT rewritten (their errors, even explicit raises, are swallowed at "
    "the call site):"
)


def helper():
    out = []
    raise LookupError("from helper")


@steamroll_errors()
def caller():
    helper()
    return "caller continued"


print(" ", caller())


@steamroll_errors()
def decorated_callee():
    raise LookupError("from decorated callee")


@steamroll_errors()
def caller2():
    decorated_callee()
    return "caller2 continued"


print(" ", caller2())


@steamroll_errors()
def recursive(n):
    if n == 0:
        raise ValueError("bottom")
    recursive(n - 1)
    return f"level {n} continued"


print(" ", recursive(2))
expect(ValueError, recursive, 0)


@steamroll_errors()
def nested_def():
    def inner():
        raise ValueError("inner")

    inner()
    return "nested def's raise swallowed at call"


print(" ", nested_def())
print("  qualname:", recursive.__qualname__, "| previous check still passes:")
