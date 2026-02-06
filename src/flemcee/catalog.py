from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import lru_cache
import importlib.metadata
import importlib.util
from pathlib import Path
from typing import Any, Optional


@dataclass(frozen=True)
class FunctionInfo:
    name: str
    signature: Optional[str]
    doc: Optional[str]


@dataclass(frozen=True)
class ClassInfo:
    name: str
    doc: Optional[str]
    methods: list[FunctionInfo]


@dataclass(frozen=True)
class ModuleInfo:
    name: str
    file: str
    functions: list[FunctionInfo]
    classes: list[ClassInfo]


def _find_stub_root() -> Optional[Path]:
    spec = importlib.util.find_spec("fl_studio_api_stubs")
    if spec is None or not spec.submodule_search_locations:
        return None
    return Path(list(spec.submodule_search_locations)[0])


def _signature_from_node(node: ast.AST, source: str) -> Optional[str]:
    segment = ast.get_source_segment(source, node)
    if not segment:
        return None
    first_line = segment.splitlines()[0].strip()
    if first_line.startswith("async def "):
        header = first_line[len("async def ") :]
    elif first_line.startswith("def "):
        header = first_line[len("def ") :]
    else:
        return None
    if ":" in header:
        header = header.split(":", 1)[0].strip()
    return header


def _parse_stub_file(path: Path) -> ModuleInfo:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions: list[FunctionInfo] = []
    classes: list[ClassInfo] = []

    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            functions.append(
                FunctionInfo(
                    name=node.name,
                    signature=_signature_from_node(node, source),
                    doc=ast.get_docstring(node),
                )
            )
        elif isinstance(node, ast.ClassDef):
            methods: list[FunctionInfo] = []
            for child in node.body:
                if isinstance(child, ast.FunctionDef):
                    methods.append(
                        FunctionInfo(
                            name=child.name,
                            signature=_signature_from_node(child, source),
                            doc=ast.get_docstring(child),
                        )
                    )
            classes.append(
                ClassInfo(
                    name=node.name,
                    doc=ast.get_docstring(node),
                    methods=methods,
                )
            )

    return ModuleInfo(
        name="",
        file=str(path),
        functions=functions,
        classes=classes,
    )


def _module_name_from_path(root: Path, path: Path) -> str:
    rel = path.relative_to(root)
    return ".".join(rel.with_suffix("").parts)


@lru_cache(maxsize=1)
def get_stub_catalog() -> dict[str, Any]:
    root = _find_stub_root()
    if root is None:
        return {
            "ok": False,
            "error": "fl_studio_api_stubs package not found",
        }

    modules: dict[str, ModuleInfo] = {}
    for stub_file in sorted(root.rglob("*.pyi")):
        try:
            module_name = _module_name_from_path(root, stub_file)
            info = _parse_stub_file(stub_file)
            modules[module_name] = ModuleInfo(
                name=module_name,
                file=info.file,
                functions=info.functions,
                classes=info.classes,
            )
        except SyntaxError:
            continue

    try:
        version = importlib.metadata.version("fl-studio-api-stubs")
    except importlib.metadata.PackageNotFoundError:
        version = None

    return {
        "ok": True,
        "version": version,
        "modules": modules,
    }


def summarize_catalog(catalog: dict[str, Any]) -> dict[str, Any]:
    if not catalog.get("ok"):
        return catalog
    modules: dict[str, ModuleInfo] = catalog["modules"]
    summary = []
    for name, module in sorted(modules.items()):
        summary.append(
            {
                "module": name,
                "function_count": len(module.functions),
                "class_count": len(module.classes),
            }
        )
    return {
        "ok": True,
        "version": catalog.get("version"),
        "module_count": len(summary),
        "modules": summary,
    }


def module_detail(
    catalog: dict[str, Any],
    module: str,
    include_docs: bool = False,
) -> dict[str, Any]:
    if not catalog.get("ok"):
        return catalog
    modules: dict[str, ModuleInfo] = catalog["modules"]
    if module not in modules:
        return {
            "ok": False,
            "error": f"Module '{module}' not found",
        }

    info = modules[module]
    def _fn_payload(fn: FunctionInfo) -> dict[str, Any]:
        payload = {
            "name": fn.name,
            "signature": fn.signature,
        }
        if include_docs:
            payload["doc"] = fn.doc
        return payload

    def _class_payload(cls: ClassInfo) -> dict[str, Any]:
        payload = {
            "name": cls.name,
            "methods": [_fn_payload(m) for m in cls.methods],
        }
        if include_docs:
            payload["doc"] = cls.doc
        return payload

    return {
        "ok": True,
        "version": catalog.get("version"),
        "module": module,
        "file": info.file,
        "functions": [_fn_payload(fn) for fn in info.functions],
        "classes": [_class_payload(cls) for cls in info.classes],
    }


def lookup_symbol(
    catalog: dict[str, Any],
    symbol: str,
    include_docs: bool = False,
) -> dict[str, Any]:
    if not catalog.get("ok"):
        return catalog
    symbol_lower = symbol.lower()
    modules: dict[str, ModuleInfo] = catalog["modules"]
    matches: list[dict[str, Any]] = []
    for module_name, info in modules.items():
        for fn in info.functions:
            if symbol_lower in fn.name.lower():
                entry = {
                    "kind": "function",
                    "module": module_name,
                    "name": fn.name,
                    "signature": fn.signature,
                }
                if include_docs:
                    entry["doc"] = fn.doc
                matches.append(entry)
        for cls in info.classes:
            if symbol_lower in cls.name.lower():
                entry = {
                    "kind": "class",
                    "module": module_name,
                    "name": cls.name,
                }
                if include_docs:
                    entry["doc"] = cls.doc
                matches.append(entry)
            for method in cls.methods:
                if symbol_lower in method.name.lower():
                    entry = {
                        "kind": "method",
                        "module": module_name,
                        "class": cls.name,
                        "name": method.name,
                        "signature": method.signature,
                    }
                    if include_docs:
                        entry["doc"] = method.doc
                    matches.append(entry)
    return {
        "ok": True,
        "version": catalog.get("version"),
        "symbol": symbol,
        "matches": matches,
    }


def resolve_symbol(
    catalog: dict[str, Any],
    target: str,
    include_docs: bool = False,
) -> dict[str, Any]:
    if not catalog.get("ok"):
        return catalog
    parts = [part for part in target.split(".") if part]
    if not parts:
        return {"ok": False, "error": "Target is empty."}

    modules: dict[str, ModuleInfo] = catalog["modules"]

    for module_name, info in modules.items():
        if module_name == parts[0]:
            # module.function
            if len(parts) == 2:
                for fn in info.functions:
                    if fn.name == parts[1]:
                        payload = {
                            "ok": True,
                            "kind": "function",
                            "module": module_name,
                            "name": fn.name,
                            "signature": fn.signature,
                        }
                        if include_docs:
                            payload["doc"] = fn.doc
                        return payload
            # module.Class.method or module.Class
            if len(parts) >= 2:
                for cls in info.classes:
                    if cls.name == parts[1]:
                        if len(parts) == 2:
                            payload = {
                                "ok": True,
                                "kind": "class",
                                "module": module_name,
                                "name": cls.name,
                            }
                            if include_docs:
                                payload["doc"] = cls.doc
                            return payload
                        if len(parts) == 3:
                            for method in cls.methods:
                                if method.name == parts[2]:
                                    payload = {
                                        "ok": True,
                                        "kind": "method",
                                        "module": module_name,
                                        "class": cls.name,
                                        "name": method.name,
                                        "signature": method.signature,
                                    }
                                    if include_docs:
                                        payload["doc"] = method.doc
                                    return payload
    return {"ok": False, "error": f"Target '{target}' not found."}
