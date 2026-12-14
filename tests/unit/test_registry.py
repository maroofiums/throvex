import pytest

import throvex.registry as reg
from throvex.registry import ADMISSION, BACKENDS, ESTIMATORS, SCHEDULERS, Registry, RegistryError
from throvex.scheduler import FcfsPolicy, PriorityPolicy
from throvex.sdk import SchedulingPolicy


class FakeEntryPoint:
    def __init__(self, name, factory):
        self.name, self._factory = name, factory

    def load(self):
        return self._factory


def patch_eps(monkeypatch, *eps):
    monkeypatch.setattr(
        reg, "entry_points", lambda group: list(eps) if group == "throvex.scheduler" else []
    )


class LifoPolicy:
    name = "lifo"

    def __init__(self):
        self._items = []

    def push(self, req, now):
        self._items.append(req)

    def pop(self, snapshot, now):
        return self._items.pop() if self._items else None

    def remove(self, request_id):
        return False

    def __len__(self):
        return len(self._items)


def test_builtin_names_and_creation():
    assert SCHEDULERS.names() == ["fcfs", "priority", "sjf-estimate"]
    assert isinstance(SCHEDULERS.create("fcfs"), FcfsPolicy)
    assert isinstance(SCHEDULERS.create("priority"), PriorityPolicy)
    assert ESTIMATORS.create("heuristic-v1", prefill_tokens_per_s=10.0, decode_tokens_per_s=5.0)
    assert ADMISSION.create("feasibility", clamp=True)
    assert BACKENDS.create("fake", slots=1)


def test_unknown_name_lists_alternatives():
    with pytest.raises(RegistryError, match="available"):
        SCHEDULERS.create("nope")


def test_third_party_plugin_is_discovered_validated_and_usable(monkeypatch):
    patch_eps(monkeypatch, FakeEntryPoint("lifo", LifoPolicy))
    assert "lifo" in SCHEDULERS.names()
    p = SCHEDULERS.create("lifo")
    assert isinstance(p, SchedulingPolicy) and p.name == "lifo"


def test_plugin_cannot_shadow_builtin_or_duplicate(monkeypatch):
    patch_eps(monkeypatch, FakeEntryPoint("fcfs", LifoPolicy))
    with pytest.raises(RegistryError, match="shadows"):
        SCHEDULERS.names()
    patch_eps(monkeypatch, FakeEntryPoint("lifo", LifoPolicy), FakeEntryPoint("lifo", LifoPolicy))
    with pytest.raises(RegistryError, match="two plugins"):
        SCHEDULERS.names()


def test_plugin_must_satisfy_protocol_and_match_its_registered_name(monkeypatch):
    patch_eps(monkeypatch, FakeEntryPoint("broken", lambda: object()))
    with pytest.raises(RegistryError, match="does not satisfy"):
        SCHEDULERS.create("broken")
    patch_eps(monkeypatch, FakeEntryPoint("alias", LifoPolicy))  # object says name='lifo'
    with pytest.raises(RegistryError, match="named"):
        SCHEDULERS.create("alias")


def test_generic_registry_without_plugins():
    r = Registry("throvex.nothing", {"fcfs": FcfsPolicy}, SchedulingPolicy)
    assert r.names() == ["fcfs"]
