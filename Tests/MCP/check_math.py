"""Independent, fixed SymPy verification of the captured synthetic variant only."""

import sympy as sp


def run():
    x, a = sp.symbols("x a", real=True)
    y = x**2 - 4 * x + 5
    assert sp.expand(y - ((x - 2) ** 2 + 1)) == 0
    assert sp.solve(sp.diff(y, x), x) == [2]
    assert sp.diff(y, x, 2) == 2
    for point, value in [(a + 3, (a + 1) ** 2 + 1), (2, 1), (a, (a - 2) ** 2 + 1)]:
        assert sp.expand(y.subs(x, point) - value) == 0
    for i in [-9, -2, -1, 0, 1, 2, 3, 9]:
        result = sp.minimum(y, x, sp.Interval(i, i + 3))
        assert result == (
            (i + 1) ** 2 + 1 if i < -1 else 1 if i <= 2 else (i - 2) ** 2 + 1
        )
        print(i, result)
    print("SymPy", sp.__version__, "OK")


if __name__ == "__main__":
    run()
