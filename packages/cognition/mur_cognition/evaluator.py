"""Evaluador de resultados.

Comprueba que un resultado cumple la tarea y que la evidencia de ejecución
es internamente coherente: esto distingue una ejecución real de una
respuesta que simplemente "afirma" haberse ejecutado. La verificación
estructural (hashes, procedencia, identificadores) es necesaria pero no
suficiente por sí sola; se complementa con validación cruzada entre MURs
cuando el presupuesto y las políticas lo permiten.
"""

from __future__ import annotations

import hashlib
from typing import Any

EVIDENCE_KINDS = ("model_response", "tool_output", "composite", "verdict")


class Evaluator:
    def evaluate(self, task: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        """Evalúa el resultado de una tarea local; devuelve {ok, score, issues}."""
        issues: list[str] = []
        score = 1.0

        if not isinstance(result, dict):
            return {"ok": False, "score": 0.0, "issues": ["el resultado no es un objeto"]}
        if not result.get("ok"):
            issues.append(f"resultado marcado como fallido: {result.get('error', '')}")
            score = 0.0

        output = str(result.get("output", ""))
        if not output.strip():
            issues.append("resultado sin salida")
            score = min(score, 0.2)

        evidence = result.get("evidence") or {}
        issues.extend(self._check_evidence(evidence, output))

        expected = str(task.get("expected_contains", "") or "")
        if expected and expected not in output:
            issues.append("la salida no contiene el fragmento esperado")
            score = min(score, 0.5)

        # `ok` es estricto: cualquier issue bloquea la aceptación. `score`
        # conserva la señal de calidad parcial para el registro.
        return {"ok": len(issues) == 0, "score": score, "issues": issues}

    def verify_delegation(
        self, delivery: dict[str, Any], task: dict[str, Any], local_mur_id: str
    ) -> dict[str, Any]:
        """Verifica una entrega delegada (TASK_DELIVERY) antes de integrarla."""
        issues: list[str] = []
        if delivery.get("task_id") != task.get("id"):
            issues.append("la entrega no corresponde a la tarea solicitada")
        if delivery.get("collab_id") and task.get("collab_id"):
            if delivery.get("collab_id") != task.get("collab_id"):
                issues.append("identificador de colaboración inconsistente")
        result = delivery.get("result") or {}
        inner = self.evaluate(task, result)
        issues.extend(inner["issues"])
        origin = delivery.get("origin_mur_id", "")
        if origin and origin != local_mur_id and not task.get("owner_mur_id"):
            issues.append("procedencia de la entrega no verificable")
        return {
            "ok": not issues,
            "score": inner["score"],
            "issues": issues,
            "result": result,
        }

    @staticmethod
    def _check_evidence(evidence: dict[str, Any], output: str) -> list[str]:
        issues: list[str] = []
        if not evidence:
            issues.append("sin evidencia de ejecución")
            return issues
        kind = evidence.get("kind", "")
        if kind not in EVIDENCE_KINDS:
            issues.append(f"tipo de evidencia desconocido: {kind}")
        if not evidence.get("executed_at"):
            issues.append("la evidencia no indica cuándo se ejecutó")
        if kind == "model_response":
            if not evidence.get("provider"):
                issues.append("evidencia de modelo sin proveedor")
            prompt_hash = evidence.get("prompt_hash", "")
            response_hash = evidence.get("response_hash", "")
            if not prompt_hash or not response_hash:
                issues.append("evidencia de modelo sin hashes")
            elif response_hash != hashlib.sha256(output.encode("utf-8")).hexdigest():
                # La salida no corresponde al hash declarado: la evidencia
                # no acredita una ejecución real de este contenido.
                issues.append("evidencia inconsistente: la salida no corresponde al hash declarado")
        return issues