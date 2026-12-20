"""Name-based registries for THROVEX extension points (ADR 0006).

Status: implemented (unit-tested). Built-ins are registered in code. Third-party packages add
implementations through Python entry points, for example in their pyproject.toml:

    [project.entry-points."throvex.scheduler"]
    my-policy = "my_package.policies:MyPolicy"

Rules that protect reproducibility: a plugin may not shadow a built-in name, two plugins may
not claim one name, the created object must satisfy the extension protocol, and its ``name``
attribute must equal the registered name (traces record that name).
"""

from __future__ import annotations

from collections.abc import Callable
from importlib.metadata import entry_points
from typing import Any, Generic, TypeVar

from throvex.admission import BacklogBudgetAdmission, CompositeAdmission, FeasibilityAdmission
from throvex.backends import FakeBackend, LlamaCppBackend
from throvex.estimator import HeuristicEstimator
from throvex.scheduler import FcfsPolicy, PriorityPolicy, SjfEstimatePolicy
from throvex.sdk.protocols import (
    AdmissionPolicy,
    InferenceBackend,
    SchedulingPolicy,
    WorkloadEstimator,
)

T = TypeVar("T")


class RegistryError(Exception):
    """A component name is unknown, ambiguous, or the created object breaks the contract."""


class Registry(Generic[T]):
    """Maps names to factories for one extension point (built-ins plus entry-point plugins).

    Four instances exist: ``SCHEDULERS``, ``ADMISSION``, ``ESTIMATORS`` and ``BACKENDS``.

    Args:
        group: Entry-point group name, for example ``"throvex.scheduler"``.
        builtins: Built-in factories by name.
        protocol: Protocol every created object must satisfy.

    Example:
        >>> from throvex.registry import SCHEDULERS
        >>> SCHEDULERS.names()
        ['fcfs', 'priority', 'sjf-estimate']
        >>> SCHEDULERS.create("fcfs").name
        'fcfs'
    """

    def __init__(self, group: str, builtins: dict[str, Callable[..., T]], protocol: type) -> None:
        self.group = group
        self._builtins = dict(builtins)
        self._protocol = protocol

    def _plugins(self) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for ep in entry_points(group=self.group):
            if ep.name in self._builtins:
                raise RegistryError(f"plugin {ep.name!r} shadows a built-in in {self.group}")
            if ep.name in found:
                raise RegistryError(f"two plugins claim {ep.name!r} in {self.group}")
            found[ep.name] = ep
        return found

    def names(self) -> list[str]:
        """Return the sorted names of all built-ins and discovered plugins.

        Raises:
            RegistryError: If a plugin shadows a built-in or two plugins claim one name.
        """
        return sorted(set(self._builtins) | set(self._plugins()))

    def create(self, name: str, **kwargs: Any) -> T:
        """Create a component by name.

        Args:
            name: Registered name.
            **kwargs: Options passed to the factory.

        Returns:
            The new component.

        Raises:
            RegistryError: If the name is unknown, the object does not satisfy the protocol, or
                its ``name`` attribute differs from the registered name.
            TypeError: If the factory rejects the options.
            ValueError: If the factory validates the options and rejects them.
        """
        if name in self._builtins:
            factory: Callable[..., T] = self._builtins[name]
        else:
            ep = self._plugins().get(name)
            if ep is None:
                raise RegistryError(f"unknown {self.group} {name!r}; available: {self.names()}")
            factory = ep.load()
        obj = factory(**kwargs)
        if not isinstance(obj, self._protocol):
            raise RegistryError(f"{name!r} does not satisfy {self._protocol.__name__}")
        if getattr(obj, "name", None) != name:
            raise RegistryError(f"{name!r} created an object named {getattr(obj, 'name', None)!r}")
        return obj


SCHEDULERS: Registry[SchedulingPolicy] = Registry(
    "throvex.scheduler",
    {"fcfs": FcfsPolicy, "priority": PriorityPolicy, "sjf-estimate": SjfEstimatePolicy},
    SchedulingPolicy,
)
ADMISSION: Registry[AdmissionPolicy] = Registry(
    "throvex.admission",
    {
        "feasibility": FeasibilityAdmission,
        "backlog-budget": BacklogBudgetAdmission,
        "composite": CompositeAdmission,
    },
    AdmissionPolicy,
)
ESTIMATORS: Registry[WorkloadEstimator] = Registry(
    "throvex.estimator", {"heuristic-v1": HeuristicEstimator}, WorkloadEstimator
)
BACKENDS: Registry[InferenceBackend] = Registry(
    "throvex.backend", {"fake": FakeBackend, "llamacpp": LlamaCppBackend}, InferenceBackend
)
