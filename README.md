# `@steamroll_errors`
A Python decorator which "steamrolls" any unhandled errors and forces the decorated function to
continue execution while ignoring / logging the lines which raised errors.

## Read the Blog Post
Read my blog post discussing this library at
[The Russo Block](https://therussoblock.com/projects/python-steamroll-errors)! 😊

## Usage
Developed for Python 3.15. Not tested against other versions of Python.

Works only on functions defined using `def` and `async def` statements. Works with other decorators
but requires that the `@steamroll_errors` decorator come last (just before the `def` statement).

### Without Arguments
```python
# Use the decorator by itself (without arguments) to achieve default behavior.
# I.e. all unhandled Exception types will be steamrolled without logging.
@steamroll_errors
def bad_function(x: int, y: float) -> complex:
    b = 1 / 0  # raises ZeroDivisionError
    a = int("hello")  # raises ValueError
    d = open("./fake_file.txt", "a")  # raises FileNotFoundError

    o = 3 + 3  # lines which don't produce errors go through the same as usual. :)
    k = float(3.14)

    return x + (y * 1j)
```

### With Arguments
```python
# Alternatively, the decorator takes two arguments:
# 1) errors_to_propagate: Iterable[type[Exception]] -> An iterable of Exception types which should
#   *not* be steamrolled and allowed to propagate out of the decorated function.
# 2) logger: logger: Callable[[SteamrolledErrorLog], object]
#    | logging.Logger
#    | logging.LoggerAdapter
#    | SupportsWrite
#    | None = None
#   -> A keyword only argument for either a callback function which takes a SteamrolledErrorLog
#   as its sole argument OR a logging.Logger object from the Python standard library OR an object
#   which supports the `def write(self, s: str, /) -> object: ...` function call such as a
#   TextIOWrapper returned from a typical `open()` call in Python OR None which is the default
#   argument and produces no logs for any errors which are steamrolled.

ERROR_LOGGER = open("./steamrolled_errors.log", "+a", encoding="utf-8")


@steamroll_errors([FileNotFoundError, TypeError], logger=ERROR_LOGGER)
def bad_function(x: int, y: float) -> complex:
    b = 1 / 0  # raises ZeroDivisionError
    a = int("hello")  # raises ValueError
    d = open("./fake_file.txt", "a")  # raises FileNotFoundError

    o = 3 + 3  # lines which don't produce errors go through the same as usual. :)
    k = float(3.14)

    return x + (y * 1j)


if __name__ == "__main__":
    # FileNotFoundError propagates out of this function and crashes the program.
    bad_function(100, 2.77)
```

### Additional Notes
The decorator recurses into nested blocks like `if-elif-else`, `for`, `while`, `with`, etc. and 
re-writes each line within those blocks to also steamroll errors *EXCEPT* for
`try-except-else-finally` blocks. In the case of `try-except-else-finally` blocks only the lines of
code appearing within the `else` and `finally` blocks are wrapped. Any error which is raised
(or re-raised) within the `except` block is only steamrolled if it escapes due to no except cases
matching or an explicit re-raise of the exception within the `except-else-finally` logic.

The decorator does *NOT* recurse into any scope besides the original decorated function meaning
that caling another function from your decorated function does not affect the internals of that
function (it only steamrolls errors which manage to escape that specific call) and it does not alter
any `def`, `async def`, or `class` statements which appear *inside* the decorated function such as
local helper functions.

## Attribution
Author:
Anthony A. Russo, anthony@therussoblock.com, [anthonyarusso on GitHub](https://github.com/anthonyarusso)

Co-Authored using [Claude AI](https://claude.ai/).