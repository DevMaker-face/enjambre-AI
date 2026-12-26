# Señalización MUR (opcional)

Servicio experimental de reenvío de frames entre nodos. **Fuera del
alcance del MVP**: el sistema funciona en red local sin él.

## Qué hace

- Mantiene conexiones WebSocket persistentes identificadas por `mur_id`.
- Reenvía frames (`{"to": ..., "frame": ...}`) sin interpretarlos.
- No almacena nada en disco, no decide relaciones, no ve contenido
  descifrado (el tráfico entre nodos es AEAD extremo a extremo).
- Endpoint `/health` y `/nodes` para monitoreo y descubrimiento declarativo.
- Los nodos pueden declarar su endpoint WS (`__register_endpoint__`);
  esto es solo informativo, nunca se usa como prueba de identidad.

## Qué NO resuelve

- NAT traversal (la señalización no hace hole-punching: ambos nodos
  deben poder conectar al servidor de señalización; en LAN esto no aplica).
- TLS de transporte (ejecutar detrás de un proxy TLS en despliegues
  reales; usar `wss://` para el señalizador).
- STUN/TURN (para descubrir direcciones públicas y retransmitir tráfico
  cuando la conexión directa falle; requiere infraestructura externa).
- Disponibilidad/HA (proceso único en el MVP).

## Ejecución

```bash
pip install fastapi uvicorn
MUR_SIGNALING_HOST=0.0.0.0 MUR_SIGNALING_PORT=8200 \
  uvicorn server:app --port 8200
```

## Integración con nodos MUR

Configurar la variable de entorno `MUR_RELAY_ENDPOINT` en cada nodo:

```powershell
$env:MUR_RELAY_ENDPOINT="ws://signal-host:8200/signal/<mur_id>"
.venv\Scripts\python -m mur_node --data-dir .\data-node1 --port 8101 --name MUR-01
```

Cuando `MUR_RELAY_ENDPOINT` está configurado, el nodo se conecta al
servidor de señalización y reenvía frames cifrados a través de él si la
conexión directa no está disponible. El handshake MUR-HS-V2 ocurre
end-to-end; el señalizador nunca ve claves privadas ni contenido
descifrado.

## Prerrequisitos para conectividad entre redes independientes

- Servidor de señalización accesible desde todas las redes (puerto 8200 o el configurado).
- Servidores STUN para descubrimiento de direcciones públicas (configurar `MUR_STUN_SERVERS`).
- Servidor TURN para relay cuando la conexión directa falle (configurar `MUR_TURN_URL`, `MUR_TURN_USERNAME`, `MUR_TURN_CREDENTIAL`).
- TLS en el señalizador y en los nodos para despliegues fuera de LAN.
