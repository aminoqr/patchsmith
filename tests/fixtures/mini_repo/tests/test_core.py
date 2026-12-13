from calc.core import Calculator, add


def test_add():
    assert add(2, 3) == 5


def test_total():
    assert Calculator().total([1, 2, 3]) == 6
