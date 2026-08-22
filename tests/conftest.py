"""Shared pytest fixtures."""

import pytest

from ai_api_testing_agent.config.settings import get_settings


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
