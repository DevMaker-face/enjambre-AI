# Plan de Evolución MUR (INSTRUCCIÓN MAESTRA DE IMPLEMENTACIÓN)

## Estado actual vs. requerido

### FASE 2 (PRIORIDAD MÁXIMA) - Comunicación bilateral real
| Requisito | Estado actual | Qué falta |
|-----------|--------------|-----------|
| Estados de conexión granulares | 5 estados básicos | 10 estados (Identificado, Validado bilateralmente, Canal establecido, etc.) |
| Canal de comunicación separado de Relación | No existe | Modelo CommunicationChannel |
| Conversación vs Canal vs Relación | No distinguido | Modelo Conversation |
| Apertura/cierre bilateral de conversaciones | No existe | Flujo bilateral con confirmación |
| Gestión de solicitudes de comunicación | Invitaciones básicas | Estados: Nueva, Pendiente, Aceptada, Activa, Aplazada, Rechazada, Bloqueada, Expirada |
| Reutilización de canales | No existe | Lógica de reutilizar canal existente |
| Recuperación de conexiones | Básica | Manejo de solicitudes pendientes, aprobaciones unilaterales, duplicación |

### FASE 3 - Integración social
| Requisito | Estado | Qué falta |
|-----------|--------|-----------|
| Presentaciones sociales | Parcial | Validación bilateral completa, evitación de duplicados |
| Círculos sociales | No existe | Modelos Circle, CircleMembership |
| Canales especializados | No existe | Modelos ChannelCategory |
| Comunicación silenciosa/audible | No existe | Preferencias de voz, detección de proximidad |

### FASE 4 - Integración con usuarios
| Requisito | Estado | Qué falta |
|-----------|--------|-----------|
| Notificaciones inteligentes | No existe | Filtros de notificación |
| Lectura audible contextual | No existe | Detección de proximidad, preferencias de voz |
| Descarte selectivo | No existe | Gestión de notificaciones con instrucciones naturales |

### FASE 5 - Asistencia y tablones
| Requisito | Estado | Qué falta |
|-----------|--------|-----------|
| Centinela/anomalías | No existe | Detección, evaluación de gravedad |
| Solicitudes de ayuda | No existe | Círculos de confianza, proximidad geográfica |
| Tablón de necesidades | No existe | Publicaciones, coincidencias |
| Publicaciones compraventa | No existe | Investigación de precios, imágenes, gestión |

## Orden de implementación
1. Modelos: CommunicationChannel, Conversation, CommunicationRequest, estados extendidos
2. Servicio social: validación bilateral, apertura/cierre conversación, reutilización canal
3. Transport: nuevos tipos de mensaje para conversación y solicitudes de comunicación
4. Contenedor nodo: handlers para nuevos mensajes
5. Frontend: pantallas para conversaciones, canales, solicitudes
6. Pruebas de integración (2 nodos reales)