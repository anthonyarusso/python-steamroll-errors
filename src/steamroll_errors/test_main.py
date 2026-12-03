import asyncio
import time

from steamroll_errors import steamroll_errors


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

    asyncio.run(async_main())
