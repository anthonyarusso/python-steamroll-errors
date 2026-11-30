from steamroll_errors import steamroll_errors


@steamroll_errors()
def my_good_function(x: int) -> int:
    return x + 2


@steamroll_errors()
def my_bad_function() -> None:
    print(3 + 3)
    print(int("nope"))
    print(1 / 0)
    print("hello " + "world")
    print(my_good_function(33))


if __name__ == "__main__":
    print("Testing the `steamroll_errors` decorator...")
    my_bad_function()
