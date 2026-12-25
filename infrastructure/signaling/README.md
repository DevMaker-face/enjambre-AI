# Señalización MUR (opcional)

Servicio experimental de reenvío de frames entre nodos. **Fuera del
alcance del MVP**: el sistema funciona en red local sin él.

## Qué hace

- Mantiene conexiones WebSocket persistentes identificadas por `mur_id`.
- Reenvía frames (`{"to": ..., "frame": ...}`) sin interpretarlos.
- No almacena nada en disco, no decide relaciones, no ve contenido
  descifrado (el tráfico entre nodos es AEAD extremo a extremo).

## Qué NO resuelve

- NAT traversal (la señalización no holes-punches: ambos nodos deben
  poder conectar; en LAN esto no aplica).
- TLS de transporte (ejecutar detrás de un proxy TLS en despliegues
  reales).
- Disponibilidad/HA (proceso único en el MVP).

## Ejecución

```bash
pip install fastapi uvicorn
uvicorn server:app --port 8200
```

Integración con nodos: trabajo futuro (el transporte MUR diala
directamente `ws://par:puerto/ws/node`; un modo "relay" usaría este
servicio como endpoint intermedio). Ver docs/SECURITY.md, sección
"Conectividad remota".