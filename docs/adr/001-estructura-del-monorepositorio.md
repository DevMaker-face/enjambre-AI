# ADR-001: Estructura del monorepositorio y paquete kernel

**Fecha**: 2026-12-24 · **Estado**: aceptada

## Contexto

La especificación fija un monorepositorio con `packages/<dominio>/` como
límites de responsabilidad y un monolito modular por nodo (sin
microservicios en el MVP). Python necesita un empaquetado limpio para
importar esos dominios sin colisiones de nombres globales.

## Decisión

1. **Una sola distribución Python** (`mur` en `pyproject.toml`) con
   mapeo explícito `package-dir`: cada `packages/<dominio>/mur_<dominio>/`
   se instala como paquete deimportable `mur_<dominio>`, y
   `apps/node/mur_node/` como `mur_node` (+ subpaquete `mur_node.api`).
   Evita 13 instalaciones editables y colisiones con nombres genéricos
   (`identity`, `security`, `memory`… como top-level).
2. **Adición del paquete `mur_kernel`** (no listado en la especificación):
   núcleo compartido (ids, canonical JSON, reloj, config atómica,
   Base/UnitOfWork/migraciones, EventBus, protocolos `LocalIdentity`/
   `EventSink`, jerarquía de errores). Razón: evita que los paquetes de
   dominio dependan de `mur_node` (la aplicación) para la capa de datos,
   manteniendo un DAG de dependencias estricto:
   `kernel ← {dominios} ← mur_node`.
3. **Inversión de dependencias vía protocols**: los servicios de dominio
   reciben abstracciones (`LocalIdentity`, `EventSink`) y `mur_node`
   inyecta las implementaciones; la cooperación y el motor se comunican
   por EventBus, no por imports circulares.
4. Layout plano dentro de cada paquete (módulos, no sub-paquetes), para
   que la lista explícita de `packages` en pyproject sea completa y
   determinista.

## Consecuencias

- positives: instalación única, imports explícitos sin colisiones,
  dependencias acíclicas verificables, límites de dominio respetados.
- negativas: la lista de paquetes en pyproject debe mantenerse manual al
  añadir sub-paquetes (mitigado: layout plano por convención).
- La desviación de la estructura literal (carpeta `kernel/` adicional)
  queda documentada aquí y en el README.