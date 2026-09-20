from __future__ import annotations

import kodfc


def test_all_public_exports_resolve() -> None:
    assert all(getattr(kodfc, name) is not None for name in kodfc.__all__)
