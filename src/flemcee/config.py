from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Optional

from flapi import _consts as fl_consts


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _str_env(name: str, default: Optional[str]) -> Optional[str]:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value if value else default


@dataclass(frozen=True)
class FlemceeConfig:
    transport: str = os.getenv("FLEMCEE_TRANSPORT", "streamable-http")
    req_port: str = os.getenv("FLEMCEE_REQ_PORT", fl_consts.DEFAULT_REQ_PORT)
    res_port: str = os.getenv("FLEMCEE_RES_PORT", fl_consts.DEFAULT_RES_PORT)
    connect_on_start: bool = _bool_env("FLEMCEE_CONNECT_ON_START", False)
    log_level: str = os.getenv("FLEMCEE_LOG_LEVEL", "INFO")
    host: str = _str_env("FLEMCEE_HOST", "127.0.0.1") or "127.0.0.1"
    port: int = _int_env("FLEMCEE_PORT", 8000)
    mount_path: Optional[str] = _str_env("FLEMCEE_MOUNT_PATH", None)
    streamable_http_path: Optional[str] = _str_env("FLEMCEE_STREAMABLE_HTTP_PATH", None)
    sse_path: Optional[str] = _str_env("FLEMCEE_SSE_PATH", None)
    generate_tools: bool = _bool_env("FLEMCEE_GENERATE_TOOLS", True)
    curated_tools: bool = _bool_env("FLEMCEE_CURATED_TOOLS", True)
