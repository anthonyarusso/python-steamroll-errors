from steamroll_errors import steamroll_errors


@steamroll_errors
def bad_function(x: int, y: float) -> complex:
    b = 1 / 0  # raises ZeroDivisionError
    a = int("hello")  # raises ValueError
    d = open("./fake_file.txt", "a")  # raises FileNotFoundError

    o = 3 + 3  # lines which don't produce errors go through the same as usual. :)
    k = float(3.14)

    return x + (y * 1j)


ERROR_LOGGER = open("./steamrolled_errors.log", "+a", encoding="utf-8")


@steamroll_errors([FileNotFoundError, TypeError], logger=ERROR_LOGGER)
def bad_function2(x: int, y: float) -> complex:
    b = 1 / 0  # raises ZeroDivisionError
    a = int("hello")  # raises ValueError
    d = open("./fake_file.txt", "a")  # raises FileNotFoundError

    o = 3 + 3  # lines which don't produce errors go through the same as usual. :)
    k = float(3.14)

    return x + (y * 1j)


if __name__ == "__main__":
    bad_function(1, 1.11111)
    # FileNotFoundError propagates out of this function and crashes the program.
    bad_function2(100, 2.77)
