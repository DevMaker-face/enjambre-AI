"""Gestor de herramientas autorizadas.

Sólo herramientas locales y seguras; ninguna ejecución remota arbitraria.
La autorización (lista blanca y interruptor global) la aplica la
gobernanza antes de invocar ``ToolManager.run``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from mur_kernel.errors import Conflict


@dataclass
class ToolResult:
    ok: bool
    output: str = ""
    error: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)


class ToolManager:
    def __init__(self) -> None:
        self._tools: dict[str, dict[str, Any]] = {
            "echo": {
                "description": "Devuelve el texto recibido (verificación de canal).",
                "args": ["text"],
            },
            "text_stats": {
                "description": "Estadísticas de un texto: caracteres, palabras y hash.",
                "args": ["text"],
            },
            "memory_search": {
                "description": "Busca en la memoria propia del MUR.",
                "args": ["query", "limit"],
            },
            "knowledge_search": {
                "description": "Busca en el conocimiento propio y compartido.",
                "args": ["query", "limit"],
            },
        }

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": meta["description"], "args": meta["args"]}
            for name, meta in self._tools.items()
        ]

    async def run(
        self, name: str, args: dict[str, Any], context: dict[str, Any] | None = None
    ) -> ToolResult:
        context = context or {}
        if name not in self._tools:
            return ToolResult(ok=False, error=f"herramienta desconocida: {name}")
        if name == "echo":
            text = str(args.get("text", ""))
            return ToolResult(
                ok=True,
                output=text,
                evidence={"kind": "tool_output", "tool": name},
            )
        if name == "text_stats":
            text = str(args.get("text", ""))
            stats = {
                "chars": len(text),
                "words": len(text.split()),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
            return ToolResult(
                ok=True,
                output=json_dumps(stats),
                evidence={"kind": "tool_output", "tool": name, **stats},
            )
        if name == "memory_search":
            memory = context.get("memory")
            if memory is None:
                return ToolResult(ok=False, error="memoria no disponible en este contexto")
            query = str(args.get("query", ""))
            limit = int(args.get("limit", 5))
            results = memory.search(query, limit=limit)
            lines = [f"- [{r['category']}] {r['title']}" for r in results]
            return ToolResult(
                ok=True,
                output="\n".join(lines) if lines else "(sin resultados)",
                evidence={"kind": "tool_output", "tool": name, "hits": len(results)},
            )
        if name == "knowledge_search":
            knowledge = context.get("knowledge")
            if knowledge is None:
                return ToolResult(ok=False, error="conocimiento no disponible en este contexto")
            query = str(args.get("query", ""))
            limit = int(args.get("limit", 5))
            results = knowledge.search(query, limit=limit)
            lines = [
                f"- {r['title']} (autor: {r.get('author_mur_id', '?')})" for r in results
            ]
            return ToolResult(
                ok=True,
                output="\n".join(lines) if lines else "(sin resultados)",
                evidence={"kind": "tool_output", "tool": name, "hits": len(results)},
            )
        return ToolResult(ok=False, error=f"herramienta sin implementación: {name}")


def json_dumps(data: Any) -> str:
    import json

    return json.dumps(data, ensure_ascii=False, sort_keys=True)