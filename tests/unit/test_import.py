"""Stage 0 smoke test: the package imports and declares no implemented features."""

import throvex


def test_version_is_pre_release():
    assert throvex.__version__.startswith("0.0")
