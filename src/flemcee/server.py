from __future__ import annotations

import base64
import inspect
import json
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from flapi.errors import (
    FlapiClientError,
    FlapiConnectionError,
    FlapiContextError,
    FlapiInvalidMsgError,
    FlapiPortError,
    FlapiServerError,
    FlapiServerExit,
    FlapiTimeoutError,
    FlapiVersionError,
)

from .catalog import (
    get_stub_catalog,
    lookup_symbol,
    module_detail,
    resolve_symbol,
    summarize_catalog,
)
from .config import FlemceeConfig
from .curated import CuratedToolkit, register_curated_tools
from .flapi_client import FlemceeFlapiClient
from .toolgen import register_stub_tools


log = logging.getLogger("flemcee")

CONFIG = FlemceeConfig()
CLIENT = FlemceeFlapiClient(CONFIG.req_port, CONFIG.res_port)

mcp = FastMCP("Flemcee", json_response=True)


def _jsonable(value: Any, depth: int = 3) -> Any:
    if depth <= 0:
        return {"__type__": type(value).__name__, "__repr__": repr(value)}
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, bytes):
        return {
            "__type__": "bytes",
            "base64": base64.b64encode(value).decode(),
            "length": len(value),
        }
    if isinstance(value, (list, tuple)):
        return [_jsonable(item, depth - 1) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _jsonable(val, depth - 1)
            for key, val in value.items()
        }
    if hasattr(value, "__dict__"):
        payload = {key: _jsonable(val, depth - 1) for key, val in value.__dict__.items()}
        payload["__type__"] = type(value).__name__
        return payload
    return {"__type__": type(value).__name__, "__repr__": repr(value)}


def _tool_error(exc: Exception) -> dict[str, Any]:
    log.error("Tool error: %s", exc, exc_info=True)
    return {
        "ok": False,
        "error": str(exc),
        "error_type": type(exc).__name__,
    }


def _status() -> dict[str, Any]:
    status = {
        "connected": CLIENT.is_connected(),
        "req_port": CONFIG.req_port,
        "res_port": CONFIG.res_port,
    }
    if CLIENT.is_connected():
        try:
            status["server_version"] = CLIENT.version()
        except Exception as exc:
            status["server_version_error"] = str(exc)
    return status


def _build_call_expression(target: str, args: list[Any], kwargs: dict[str, Any]) -> str:
    parts = [part for part in target.split(".") if part]
    if not parts:
        raise ValueError("Target must be a dotted path like 'ui.setHintMsg'.")
    payload = {
        "module": parts[0],
        "attrs": parts[1:],
        "args": args,
        "kwargs": kwargs,
    }
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    encoded_literal = repr(encoded)
    return (
        "(lambda _d: (__import__('functools').reduce(getattr, _d['attrs'], "
        "__import__('importlib').import_module(_d['module'])))(*_d['args'], **_d['kwargs']))"
        f"(__import__('json').loads(__import__('base64').b64decode({encoded_literal}).decode()))"
    )


def _ensure_connected() -> None:
    if not CLIENT.is_connected():
        CLIENT.connect()


def _exec_raw(code: str) -> str:
    _ensure_connected()
    return CLIENT.exec(code)


def _eval_raw(expression: str) -> tuple[Any, str]:
    _ensure_connected()
    return CLIENT.eval(expression)


def _call_raw(target: str, args: list[Any], kwargs: dict[str, Any]) -> tuple[Any, str]:
    expression = _build_call_expression(target, args, kwargs)
    return _eval_raw(expression)


@mcp.resource("flstudio://catalog")
def flstudio_catalog_resource() -> str:
    catalog = get_stub_catalog()
    summary = summarize_catalog(catalog)
    return json.dumps(summary, indent=2)


@mcp.resource("flstudio://module/{module}")
def flstudio_module_resource(module: str) -> str:
    catalog = get_stub_catalog()
    detail = module_detail(catalog, module, include_docs=True)
    return json.dumps(detail, indent=2)


@mcp.tool()
def fl_connect(force: bool = False) -> dict[str, Any]:
    """Connect to the Flapi server in FL Studio."""
    try:
        CLIENT.connect(force=force)
        payload = _status()
        payload["ok"] = True
        return payload
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_disconnect() -> dict[str, Any]:
    """Disconnect from the Flapi server."""
    try:
        CLIENT.close()
        payload = _status()
        payload["ok"] = True
        return payload
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_status() -> dict[str, Any]:
    """Return connection status and configuration."""
    try:
        payload = _status()
        payload["ok"] = True
        return payload
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_exec(code: str) -> dict[str, Any]:
    """Execute Python code inside FL Studio."""
    try:
        stdout = _exec_raw(code)
        return {"ok": True, "stdout": stdout}
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_eval(expression: str) -> dict[str, Any]:
    """Evaluate a Python expression inside FL Studio and return the result."""
    try:
        result, stdout = _eval_raw(expression)
        return {
            "ok": True,
            "result": _jsonable(result),
            "stdout": stdout,
        }
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_call(target: str, args: list[Any] | None = None, kwargs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Call a dotted-path function inside FL Studio (e.g. 'transport.start')."""
    try:
        safe_args = args or []
        safe_kwargs = kwargs or {}
        result, stdout = _call_raw(target, safe_args, safe_kwargs)
        return {
            "ok": True,
            "result": _jsonable(result),
            "stdout": stdout,
        }
    except Exception as exc:
        return _tool_error(exc)


@mcp.tool()
def fl_catalog(module: str | None = None, include_docs: bool = False) -> dict[str, Any]:
    """
    Return the FL Studio API catalog derived from fl-studio-api-stubs.
    """
    catalog = get_stub_catalog()
    if module:
        return module_detail(catalog, module, include_docs=include_docs)
    return summarize_catalog(catalog)


@mcp.tool()
def fl_symbol_lookup(symbol: str, include_docs: bool = False) -> dict[str, Any]:
    """
    Search the FL Studio API catalog for a symbol name.
    """
    catalog = get_stub_catalog()
    return lookup_symbol(catalog, symbol, include_docs=include_docs)


@mcp.tool()
def fl_symbol_resolve(target: str, include_docs: bool = False) -> dict[str, Any]:
    """
    Resolve a dotted symbol like 'transport.start' or 'ui.PianoRoll'.
    """
    catalog = get_stub_catalog()
    return resolve_symbol(catalog, target, include_docs=include_docs)


def main() -> None:
    logging.basicConfig(level=CONFIG.log_level)
    if CONFIG.curated_tools:
        try:
            toolkit = CuratedToolkit(_call_raw, _exec_raw, _eval_raw, _jsonable)
            result = register_curated_tools(mcp, toolkit)
            if not result.get("ok"):
                log.warning("Curated tool generation failed: %s", result.get("error"))
            else:
                log.info("Registered %s curated tools", result.get("tool_count"))
        except Exception as exc:
            log.warning("Curated tool generation failed: %s", exc)
    if CONFIG.generate_tools:
        try:
            result = register_stub_tools(mcp, fl_call)
            if not result.get("ok"):
                log.warning("Stub tool generation failed: %s", result.get("error"))
            else:
                log.info("Registered %s stub tools", result.get("tool_count"))
        except Exception as exc:
            log.warning("Stub tool generation failed: %s", exc)
    if CONFIG.connect_on_start:
        try:
            CLIENT.connect()
        except (
            FlapiPortError,
            FlapiConnectionError,
            FlapiTimeoutError,
            FlapiServerExit,
            FlapiServerError,
            FlapiClientError,
            FlapiVersionError,
            FlapiContextError,
            FlapiInvalidMsgError,
        ) as exc:
            log.warning("Startup connect failed: %s", exc)
    run_kwargs: dict[str, Any] = {"transport": CONFIG.transport}
    signature = inspect.signature(mcp.run)
    if "host" in signature.parameters:
        run_kwargs["host"] = CONFIG.host
    if "port" in signature.parameters:
        run_kwargs["port"] = CONFIG.port
    if CONFIG.mount_path and "mount_path" in signature.parameters:
        run_kwargs["mount_path"] = CONFIG.mount_path
    if CONFIG.streamable_http_path and "streamable_http_path" in signature.parameters:
        run_kwargs["streamable_http_path"] = CONFIG.streamable_http_path
    if CONFIG.sse_path and "sse_path" in signature.parameters:
        run_kwargs["sse_path"] = CONFIG.sse_path
    mcp.run(**run_kwargs)
