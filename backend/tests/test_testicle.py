# backend/tests/test_testicle.py

from backend.scratch.testicle import add, subtract


def test_addition_works() -> None:
    result = add(2, 3)
    assert result == 5

def test_subtraction_works() -> None:
    result = subtract(2, 3)
    assert result == 6
