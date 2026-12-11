"""Shared HTTP client factory.

Certificates are verified against the operating-system trust store (``truststore``) so the
backend works behind corporate TLS inspection without ever disabling verification.
"""

from __future__ import annotations

import ssl

import httpx
import truststore

DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


def ssl_context() -> ssl.SSLContext:
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def make_client(timeout: httpx.Timeout | float = DEFAULT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout, verify=ssl_context())


def make_async_client(timeout: httpx.Timeout | float = DEFAULT_TIMEOUT) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, verify=ssl_context())
