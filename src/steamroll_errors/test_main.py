import asyncio
import functools
import logging
import time

from steamroll_errors import SteamrolledErrorLog, steamroll_errors


def callback_logger(log: SteamrolledErrorLog) -> None:
    with open("./steamrolled_errors_callback.log", "+a", encoding="utf-8") as file:
        file.write(
            f"file: {log.filename} line: {log.line} "
            f"in function: {log.function} -- steamrolled {log.exception}\n"
        )
        file.flush()


_std_lib_logger = logging.Logger("std_error_logger")
_log_file_handler = logging.FileHandler("std_lib_logger.log", mode="+a", encoding="utf-8")
# _std_log_formatter = logging.Formatter("%()")
_std_lib_logger.addHandler(_log_file_handler)
_std_lib_logger.propagate = False

ERROR_LOG = open("./steamrolled_errors.log", "+a")
ERROR_CALLBACK = callback_logger
ERROR_STD_LOGGER = _std_lib_logger


class SuperDuperClass:
    def __init__(self, x: int, y: float, z: complex) -> None:
        self.x: int = x
        self.y: float = y
        self.z: complex = z

    @staticmethod
    @steamroll_errors
    def make_mistakes(a: int, b: float) -> complex:
        h = a / 0
        return a + (b * 1j)

    @property
    @steamroll_errors
    def super_x(self) -> int:
        k = self.z / 0
        return self.x * 2

    @super_x.setter
    @steamroll_errors  # <-- MUST include another decorator around the setter!
    def super_x(self, value: int) -> None:
        p = 5 / 0
        self.x = value

    @super_x.deleter
    @steamroll_errors  # <-- MUST include another decorator around the deleter!
    def super_x(self) -> None:
        uu = 15 / 0
        self.x = 0

    @steamroll_errors
    def my_super_method(self, a: int) -> int:
        return self.x + a


@steamroll_errors()
def my_good_function(x: int) -> int:
    return x + 2


@steamroll_errors
def my_bad_function() -> None:
    print(3 + 3)
    print(int("nope"))
    print(1 / 0)
    print("hello " + "world")
    print(my_good_function(33))
    print(my_other_bad_function())


@steamroll_errors
def my_other_bad_function() -> str:
    print(1 / 0)
    print(float("yippee"))
    return "bombero"


def my_undecorated_function(x: int) -> int:
    t = 9 / 0
    return x + 2


@steamroll_errors([ValueError])
def my_bypassed_function() -> None:
    x = 11 / 0
    y = 3 + 3
    int("hello")


@steamroll_errors(logger=ERROR_LOG)
def my_logged_function() -> str:
    h = 9 / 0
    x = int("hello")
    y = 3.13 * 2
    f = open("./fake_file.txt", "r")
    return "logged using SupportsWrite / TextIOWrapper"


@steamroll_errors(logger=ERROR_CALLBACK)
def my_callback_logged_function() -> str:
    h = 13 / 0
    x = int("bye")
    y = 6.7 * 2
    f = open("./fake_file2.txt", "r")
    return "log callback invoked"


@steamroll_errors(logger=ERROR_STD_LOGGER)
def my_std_lib_logged_function() -> str:
    h = 313 / 0
    x = int("au revoir")
    y = 3.08 * 19
    f = open("./fake_file3.txt", "r")
    return "logged using logging.Logger"


@steamroll_errors
def my_internal_try_except() -> str:
    x = 1 / 0
    y = 3 + 3
    suffix = ""
    try:
        f = open("./fake_file4.txt", "r")
    except FileNotFoundError as e:
        print("ignore this error: ", e)
    finally:
        z = int("finally, a whopper!")
        suffix = " -- finally block still works!"

    return "my_internal_try_except" + suffix


try:

    @steamroll_errors
    @steamroll_errors
    def my_double_decorated_function() -> str:
        x = 1 / 0
        y = 3 + 3
        return "double decorated function"
except TypeError as e:
    print(
        "Successfully caught the TypeError raised when decorating a function more than "
        "once with @steamroll_errors."
    )

try:

    @steamroll_errors
    @functools.lru_cache
    def my_lru_cached_function() -> str:
        x = 1 / 0
        y = 3 + 3
        return "my lru cached function"
except TypeError as e:
    print(
        "Successfully caught the TypeError raised when decorating a function which had another "
        "decorator appearing between @steamroll_errors and the function's def statement!"
    )


@steamroll_errors
async def my_async_function(zzz: float) -> None:
    print("Starting an asyncio.sleep()...")
    f = 111 / 0
    await asyncio.sleep(zzz)
    print("Finished sleeping! Wakey wakey!")


async def async_main() -> None:
    start = time.perf_counter()
    await asyncio.gather(my_async_function(3.14), my_async_function(2.77))
    end = time.perf_counter()

    print(f"It took {end - start:.3f} seconds for both async sleeps to complete!")


if __name__ == "__main__":
    print("Testing the `steamroll_errors` decorator...")
    my_bad_function()

    super_duper = SuperDuperClass(3, 3.14, 2 + 2.77j)
    print(super_duper.make_mistakes(2, 5.555))
    print(super_duper.super_x)
    super_duper.super_x = 15
    print(super_duper.super_x)
    print(super_duper.my_super_method(777))

    del super_duper.super_x

    # The decorator does not like lambdas and that is okay by me since they can only contain one
    # expression anyways (which means there's no reason to use steamroll_errors with them).
    # my_lambda = lambda x: x + 3
    # my_decorated_lambda = steamroll_errors(my_lambda)
    # my_lambda(100)
    # my_decorated_lambda(1000)

    my_decorated_function = steamroll_errors(my_undecorated_function)
    try:
        print(my_undecorated_function(100))
    except ZeroDivisionError:
        print("The undecorated function still raises its error...")
    print(my_decorated_function(100))

    try:

        @steamroll_errors
        class MyBadClass:
            x: int
    except TypeError as e:
        print(f"Successfully caught error from trying to decorate a statement other than def: {e}")

    try:
        print(my_bypassed_function())
    except ValueError:
        print(f"Successfully caught ValueError from 'my_bypassed_function'!")

    # Check that the different logger options all work.
    print(my_logged_function())
    print(my_callback_logged_function())
    print(my_std_lib_logged_function())
    print(my_internal_try_except())

    asyncio.run(async_main())
