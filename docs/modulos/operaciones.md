# Módulo: operaciones

> **Estado:** en desarrollo. Esta página es un esqueleto. Quien haga la sección de operaciones la completa.

## Objetivo

_Pendiente: qué operaciones permite la sección y para qué._

## Cómo funciona

_Pendiente: diagrama del flujo (propuesta → `validate_*` → confirmación del usuario → orden)._

## Página en la app

_Pendiente: barra lateral, propuesta, confirmación y resultado._

## Seguridad

Esta sección es la única que puede ejecutar órdenes, así que sigue las reglas de [seguridad.md](../seguridad.md):

- Corre en una sesión de Claude **separada** del radar de noticias y del análisis de balances (que leen texto de la web).
- Siempre **valida antes de operar** (`validate_order`, `validate_caucion`, `validate_fci_subscription`, `validate_fci_redemption`).
- Cada orden necesita la **confirmación** del usuario (paso 2 del plan de habilitación).

_Pendiente: límites, registro de operaciones y tests._

## Fórmulas

_Pendiente._

## Limitaciones

_Pendiente._
