"""Fail closed at real provider and network boundaries in offline executions."""

import os


def require_provider_access() -> None:
    if os.environ.get("MULTILANG_FORBID_NETWORK") == "1" or os.environ.get(
        "MULTILANG_FORBID_PROVIDERS"
    ) == "1":
        raise RuntimeError("Provider access is disabled")


def require_network_access() -> None:
    if os.environ.get("MULTILANG_FORBID_NETWORK") == "1":
        raise RuntimeError("Network access is disabled")