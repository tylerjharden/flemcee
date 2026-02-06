from __future__ import annotations

from typing import Any, Callable

from .catalog import get_stub_catalog


def _normalize_module_name(name: str) -> str:
    if name.endswith(".__init__"):
        return name[: -len(".__init__")]
    if name == "__init__":
        return ""
    return name


def register_stub_tools(
    mcp: Any,
    call_func: Callable[[str, list[Any] | None, dict[str, Any] | None], dict[str, Any]],
) -> dict[str, Any]:
    catalog = get_stub_catalog()
    if not catalog.get("ok"):
        return catalog

    modules = catalog["modules"]
    seen: set[str] = set()
    tool_count = 0

    for module_name, info in modules.items():
        module_name = _normalize_module_name(module_name)
        if not module_name:
            continue
        module_slug = module_name.replace(".", "_")
        for fn in info.functions:
            target = f"{module_name}.{fn.name}"
            tool_name = f"fl_{module_slug}_{fn.name}"
            if tool_name in seen:
                continue
            seen.add(tool_name)
            doc = f"Call {target} inside FL Studio."
            if fn.signature:
                doc = f"Call {target} inside FL Studio. Signature: {fn.signature}."

            def _make_tool(
                _target: str,
                _doc: str,
                _tool_name: str,
            ) -> Callable[..., dict[str, Any]]:
                def _tool(
                    args: list[Any] | None = None,
                    kwargs: dict[str, Any] | None = None,
                ) -> dict[str, Any]:
                    return call_func(_target, args, kwargs)

                _tool.__name__ = _tool_name
                _tool.__doc__ = _doc
                return _tool

            tool_fn = _make_tool(target, doc, tool_name)
            mcp.tool()(tool_fn)
            tool_count += 1

    return {
        "ok": True,
        "tool_count": tool_count,
    }
