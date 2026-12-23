"""Shared fixtures for HA integration tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def mock_bluetooth_adapters():
    """Clayr has nothing to do with Bluetooth. The test plugin's own version of this fixture
    patches a function that newer habluetooth releases no longer have, which errors every test."""
    yield
