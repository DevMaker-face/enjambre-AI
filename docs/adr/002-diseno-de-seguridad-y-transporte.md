# ADR-002: Diseño de seguridad y transporte (MUR-HS-V1)

**Fecha**: 2026-12-24 · **Estado**: aceptada

## Contexto

Requisitos: identidad criptográfica por MUR, autenticación mutua,
cifrado de transporte, firmas, protección contra replay, validación de
mensajes, control de permisos, bloqueos persistentes y revocación.
Restricción explícita: no reutilizar claves de firma como claves de
cifrado y no inventar protocolos criptográficos propios.

## Decisión

1. **Dos claves por MUR**: Ed25519 (identidad/firma) y X25519 (acuerdo
   de sesiones), generadas juntas. Separación criptográfica explícita.
2. **Handshake MUR-HS-V1** (patrón estático-estático autenticado, estilo
   Noise IX/XX simplificado, documentado):
   - `hs1`/`hs2` con firmas Ed25519 sobre payloads JSON canonizados.
   - `hs2` incluye `sha256(hs1)` → binding de transcript (inviabilidad
     de inyección/reemplazo del hello).
   - Claves de sesión: HKDF-SHA256 con salt = SHA-256(hs1||hs2) e info
     ligado a los roles (iniciador/respondedor) y mur_ids.
   - AEAD: AES-256-GCM, nonce = prefijo de sesión (derivado, único por
     sesión) || secuencia de 8 bytes estrictamente creciente por
     dirección.
3. **Cross-check TOFU**: las claves presentadas en el handshake se
   contrastan con el registro social; primer contacto arranca confianza
   por invitación firmada o anuncio mDNS con huella verificable.
4. **Entrega al menos una vez** con ACK, reintentos acotados que
   re-sellan (nueva secuencia, mismo envelope id) y deduplicación por id
   en el receptor (idempotencia). Los handlers se ejecutan **desacoplados
   del read loop** (create_task) para evitar deadlocks cuando un handler
   responde por la misma conexión esperando ACK.
5. **Cifrado en capa de aplicación siempre activo**; TLS (wss://)
   opcional como endurecimiento de transporte para despliegues remotos.
   Razón: la demo local/bridge no requiere gestión de certificados y el
   contenido viaja cifrado de todas formas.
6. **Secretos**: claves API solo por variable de entorno o
   `secrets.json` (0600); enmascarado en UI/logs; prueba automática de
   no-filtración en logs, DB y respuestas.

## Consecuencias

- positives: autenticación mutua fuerte, replay imposible a nivel de
  sesión, sin dependencias de PKI/CA, pruebas deterministas completas.
- negativas: **sin PFS** (claves estáticas); comprometidas las claves de
  largo plazo, sesiones pasadas son descifrables. Mitigación futura:
  claves efímeras por sesión (Noise_XX) o Double Ratchet; el contrato de
  frame (`t/c/s/d`) permite migrar sin romper la capa de mensajes.
- La secuencia estricta descarta reconexiones "a mitades" dentro de una
  sesión: cada reconexión genera cid+claves nuevas (comportamiento
  correcto para este modelo).