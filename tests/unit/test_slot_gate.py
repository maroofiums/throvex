import pytest

from throvex.dispatch import SlotGate, SlotInvariantError


def test_acquire_release_and_peak():
    g = SlotGate(2)
    g.acquire("a")
    g.acquire("b")
    assert g.free == 0 and g.in_flight == 2 and g.peak == 2
    g.release("a")
    assert g.free == 1


def test_overcommit_is_an_error():
    g = SlotGate(1)
    g.acquire("a")
    with pytest.raises(SlotInvariantError):
        g.acquire("b")


def test_double_acquire_and_bad_release_are_errors():
    g = SlotGate(2)
    g.acquire("a")
    with pytest.raises(SlotInvariantError):
        g.acquire("a")
    with pytest.raises(SlotInvariantError):
        g.release("zzz")


def test_invalid_capacity():
    with pytest.raises(ValueError):
        SlotGate(0)
