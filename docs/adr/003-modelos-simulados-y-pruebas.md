# ADR-003: Modelos simulados vs reales y estrategia de pruebas

**Fecha**: 2026-12-24 · **Estado**: aceptada

## Contexto

La especificación exige: pruebas deterministas con simuladores
claramente identificados, validación de integración con proveedores
reales cuando existan claves, y prohibición de depender de un único
proveedor. También exige distinguir "ejecución real" de "respuesta que
afirma haberse ejecutado".

## Decisión

1. **Simulador determinista `sim-local`** como proveedor por defecto de
   cada nodo (registrado automáticamente en el primer arranque):
   - respuestas marcadas `[SIM|modelo]` + `simulated=True` en la
     respuesta y en la evidencia;
   - modo `ECHO:` para salidas exactas verificables en pruebas;
   - cero red, cero costo → pruebas estables y rápidas.
2. **Adaptadores reales** (OpenAI, Anthropic, Gemini, Ollama) detrás de
   la misma interfaz `ProviderAdapter`; claves solo por env/secrets;
   validación de integración opt-in (se omite sin claves).
3. **Evidencia verificable**: toda ejecución de tarea produce evidencia
   `{kind, provider, model, prompt_hash, response_hash, executed_at,
   simulated}`. El verificador delegante recalcula `sha256(output)` y lo
   contrasta con `response_hash`; la inconsistencia rechaza la entrega y
   genera incidente. Esto cubre el requisito de distinguir ejecución real
   de afirmaciones (a nivel de integridad de contenido; la verificación
   de verdad semántica queda para validación cruzada entre MURs).
4. **Estrategia de pruebas por capas**:
   - unit (127): primitivas, sesiones, protocolo, gobernanza, memoria,
     social, enrutador, motor cognitivo, cooperación (con transportes
     falsos en memoria).
   - integration (15): nodo completo vía TestClient + **dos nodos reales
     con sockets WebSocket** (ciclo completo: invitación→conexión→
     mensaje→delegación→verificación→bloqueo) + persistencia tras
     reinicio.
   - security (25): suplantación, tokens, invitaciones tampered, fuga de
     secretos, exportación cifrada, rate limit, endurecimiento de
     handlers.
   - e2e (2): **tres procesos nodo independientes** (subprocess, data
     dirs separados) con el ciclo de aceptación completo + recuperación
     tras reinicio.
5. **Deadlock evitado por diseño**: los handlers de mensajería se
   ejecutan desacoplados del read loop (descubierto y corregido durante
   las pruebas de integración; lección registrada en Omoikane).

## Consecuencias

- positives: demo y CI sin claves API ni costos; pruebas deterministas
  del flujo completo; proveedores reales enchufables sin tocar lógica.
- negativas: el simulador no valida latencias/costos reales ni la
  calidad de los modelos; la validación con proveedores reales es
  opt-in y queda como paso de release (documentado en LIMITATIONS.md).