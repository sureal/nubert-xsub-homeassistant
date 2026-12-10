"""Exceptions raised by the Nubert X-Sub client."""

from __future__ import annotations


class XSubError(Exception):
    """Base error for the Nubert X-Sub client."""


class XSubConnectionError(XSubError):
    """The BLE connection to the X-Sub could not be established."""


class XSubWriteError(XSubError):
    """A command could not be written to the X-Sub."""
