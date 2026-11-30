from steamroll_errors.steamroll_errors import steamroll_errors

calls = 0


@steamroll_errors([KeyError])
def basic(x):
    global calls
    calls += 1
    out = []
    1 / 0  # type: ignore
    out.append("after zerodiv")
    for i in range(3):
        if i == 1:
            int("nope")
        out.append(i)
    try:
        raise ValueError
    except ValueError:
        out.append("handled")
        [][5]
        out.append("after index")
    return out + [x]


print(basic(9), calls, basic.__doc__, basic.__name__)


@steamroll_errors([KeyError])
def propagates():
    {}["k"]


try:
    propagates()
    print("FAIL: no raise")
except KeyError:
    print("KeyError propagated")


def outer():
    n = 10

    @steamroll_errors()
    def inner(k=1, *, j=2):
        nonlocal n
        n += k + j
        undefined_name  # type: ignore
        return n

    return inner


f = outer()
print(f(), f(k=5))


@steamroll_errors()
def gen():
    yield 1
    1 / 0  # type: ignore
    yield 2


print(list(gen()))


class C:
    @steamroll_errors([AttributeError])
    def m(self):
        return self.missing  # type: ignore


try:
    C().m()
except AttributeError:
    print("method AttributeError propagated")
