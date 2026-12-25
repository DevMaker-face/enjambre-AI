"""Bus de eventos en proceso (pub/sub síncrono, errores aislados).

Sirve para notificar cambios de estado entre servicios del mismo nodo
(sin acoplamiento imports). Los manejadores nunca deben propagar
excepciones: el bus las captura y registra.
"""

import logging
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger("mur.events")


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[dict], None]]] = defaultdict(list)

    def subscribe(self, topic: str, handler: Callable[[dict], None]) -> None:
        self._subscribers[topic].append(handler)

    def publish(self, topic: str, payload: dict[str, Any] | None = None) -> None:
        for handler in list(self._subscribers.get(topic, ())):
            try:
                handler(payload or {})
            except Exception:  # noqa: BLE001 - aislamiento total de handlers
                log.exception("handler failed for topic %s", topic)

    def topics(self) -> list[str]:
        return sorted(self._subscribers.keys())