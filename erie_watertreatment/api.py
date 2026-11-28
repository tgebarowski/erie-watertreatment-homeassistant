"""Thread-safe access to the Erie Connect API with one re-login on failure."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# The coordinator and the history import share one client and run in
# executor threads; serialize calls so a re-login can't interleave.
_LOCK = threading.Lock()


class ErieApiError(Exception):
    """The Erie Connect API returned no data, even after signing in again."""


def call_with_relogin(api, fn: Callable[..., Any], *args: Any) -> Any:
    """Call an API method, signing in once and retrying if it fails.

    erie-connect 0.4.4 and earlier do not sign in again after a 401: they
    return None, or raise AttributeError while debug-logging it.
    """
    with _LOCK:
        try:
            result = fn(*args)
            if result is not None:
                return result
        except Exception as err:  # noqa: BLE001 - any failure gets one fresh sign-in
            _LOGGER.debug("%s: API call failed (%s), signing in again", DOMAIN, type(err).__name__)
        api.login()
        result = fn(*args)
        if result is None:
            raise ErieApiError("no data after signing in again")
        return result


def get_json(api, path: str) -> Any:
    """GET a path below the API root and return the decoded JSON body."""
    return call_with_relogin(api, api._get, path).content
