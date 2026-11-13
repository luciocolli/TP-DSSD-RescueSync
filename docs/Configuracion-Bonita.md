# Configuración pendiente en Bonita Studio

Esta guía lista todo lo que hay que cambiar en el proceso `RescueSync_BPM` (`app/diagrams/RescueSync_BPM-1.0.proc`)
para que el flujo funcione de punta a punta con la aplicación web y la API del Sistema Nacional.

La aplicación web ya está lista para todo lo que sigue: los nombres de tareas, variables y entradas de contrato
que aparecen acá son los que la app usa, y tienen que coincidir **exactamente** (mayúsculas, acentos y espacios).

## Resumen

| # | Elemento de Bonita | Qué cambiar | Tarea de la lista |
|---|---|---|---|
| 1 | Pool | Crear 5 parámetros y darles valor en Configurar | 5, 17 |
| 2 | Todos los conectores REST | Reemplazar URLs, token interno y credenciales fijas por los parámetros | 5 |
| 3 | Validacion Externa | Cuerpo de `2_enviarValidacion` = `json_ofertas_consolidadas` | 1 |
| 4 | Validacion Externa | Salidas de `2_enviarValidacion`: `json_validacion` y `lotes_cubiertos` | 2 |
| 5 | Validacion Externa | Conector nuevo `3_informarValidacion` (POST a la app) | 3 |
| 6 | Evaluar Cobertura de Lotes | Marcar "No se cubren Lotes" como flujo por defecto | 2 |
| 7 | Seleccionar y Adjudicar Ofertas | Entrada de contrato `ofertasAdjudicadasInput` y operación a `payLoadOfertas` | 7, 8 |
| 8 | Registrar Compromiso Nacional | Conector de token antes del compromiso; salida `codigo_compromiso` | 4 |
| 9 | Liberar Recursos | Conector de token antes de la liberación | 4 |
| 10 | Organización y perfiles | Usuario técnico con perfil Administrator para la app | 14 |

Las tareas "Decidir Curso de Accion", "Monitorear tareas" y "Recibe notificacion y marca actividades finalizadas"
**no necesitan cambios**: la app ya las ejecuta con los contratos que tienen hoy (ver sección 9).

Variables nuevas a crear en el pool (Datos del pool, tipo **Texto** salvo que se indique):

| Variable | Tipo | Para qué |
|---|---|---|
| `json_validacion` | Texto | Respuesta de la validación nacional, que se reenvía a la app |
| `codigo_compromiso` | Entero | Código HTTP del compromiso nacional; la app lo muestra en Monitoreo (409 = sin stock) |

Las variables `json_ofertas_consolidadas`, `payLoadOfertas`, `lotes_cubiertos`, `opcionElegida` y
`nationalAccessToken` ya existen y se reutilizan. `payloadOfertas` (con "l" minúscula) **no existe**: es el error
de la tarea 1.

---

## 1. Parámetros del proceso (tareas 5 y 17)

En el pool **Proceso de Gestion de Emergencia RescueSync** > pestaña **Datos** > **Parámetros**, crear:

| Parámetro | Tipo | Valor local | Valor con la API en Render |
|---|---|---|---|
| `urlAppLocal` | Texto | `http://localhost:8000` | `http://localhost:8000` |
| `tokenInterno` | Texto | el `BONITA_API_TOKEN` de `app_local/.env` | igual |
| `urlNacional` | Texto | `http://localhost:8001` | `https://<servicio>.onrender.com` |
| `nacionalClientId` | Texto | usuario de sistema de la API nacional | igual |
| `nacionalClientSecret` | Texto | contraseña de ese usuario | igual |

- Sin barra final en las URLs.
- `nacionalClientId` / `nacionalClientSecret` son el usuario y la contraseña de un usuario con rol `system` en la API
  nacional (hoy el diagrama manda `client_id=bonita&client_secret=bpm`).
- Los valores se cargan en **Configurar** (botón de la barra) > entorno **Local** > **Parámetros**. Para el
  deploy final (tarea 17) alcanza con cambiar `urlNacional` ahí y volver a desplegar: no hay que tocar ningún
  conector.

## 2. Usar los parámetros en los conectores (tarea 5)

Reemplazar cada valor fijo por una expresión Groovy (botón del lápiz > Script):

| Tarea / conector | Campo | Expresión nueva |
|---|---|---|
| Solicitar Listado Consolidado de Ofertas / `listadoOfertas` | URL | `urlAppLocal + "/api/emergencies/" + emergencia_id + "/offers/"` |
| idem | Header `X-Internal-Token` | `tokenInterno` |
| Validacion Externa / `1_obtenerToken` | URL | `urlNacional + "/api/auth/token/"` |
| idem | Body (hoy es un patrón) | `"grant_type=client_credentials&client_id=" + nacionalClientId + "&client_secret=" + nacionalClientSecret` |
| Validacion Externa / `2_enviarValidacion` | URL | `urlNacional + "/api/validations/"` |
| Registrar Compromiso Nacional / `registrarCompromiso` | URL | `urlNacional + "/api/emergencies/" + emergencia_id + "/commitments/"` |
| Liberar Recursos / `liberarRecursos` | URL | `urlNacional + "/api/emergencies/" + emergencia_id + "/release/"` |

## 3. Unificar la variable del payload (tarea 1)

En **Validacion Externa** > conector `2_enviarValidacion` > Body, cambiar `return payloadOfertas` por:

```groovy
return json_ofertas_consolidadas
```

`json_ofertas_consolidadas` es la variable que carga el GET al vencer el temporizador.

## 4. Guardar el resultado y cargar `lotes_cubiertos` (tarea 2)

En **Validacion Externa** > conector `2_enviarValidacion` > **Operaciones de salida**, agregar:

| Variable destino | Valor |
|---|---|
| `json_validacion` | salida `bodyAsString` |
| `lotes_cubiertos` | Script (abajo) |

```groovy
import groovy.json.JsonSlurper
try {
    return new JsonSlurper().parseText(bodyAsString)?.all_lots_covered == true
} catch (Exception e) {
    return false
}
```

Si la API nacional responde con error, el script devuelve `false` y el caso va al Coordinador en lugar de
fallar.

## 5. Informar la validación a la app (tarea 3)

En **Validacion Externa**, agregar un conector **de salida** (Conectores de salida / "al finalizar"), REST POST,
llamado `3_informarValidacion`:

| Campo | Valor |
|---|---|
| URL | `urlAppLocal + "/api/emergencies/" + emergencia_id + "/validation/"` |
| Content-Type | `application/json` |
| Charset | `UTF-8` |
| Header | `X-Internal-Token` = `tokenInterno` |
| Body | `return json_validacion` |

Con esto la app marca cada oferta como validada o rechazada, guarda si es principal o de apoyo, la cantidad
habilitada y los motivos, y mueve la emergencia a "Esperando decisión del coordinador" o a "Esperando
adjudicación" según `all_lots_covered` (el mismo dato que usa la compuerta). El endpoint es idempotente: si Bonita
reintenta, no pasa nada.

## 6. Compuerta "Evaluar Cobertura de Lotes" (tarea 2)

Las condiciones actuales (`lotes_cubiertos == true` / `lotes_cubiertos == false`) están bien. Recomendado: marcar
el flujo **"No se cubren Lotes"** como **flujo por defecto**, así un valor nulo nunca deja el caso trabado.

## 7. "Seleccionar y Adjudicar Ofertas" (tareas 7 y 8)

La app ejecuta esta tarea con el JSON de las ofertas que adjudicó el operador, en el mismo formato que el GET
consolidado. Eso reemplaza el "volver a pedir el consolidado con `?status=adjudicated`": Bonita ya recibe
solamente las adjudicadas, sin otro conector.

1. **Contrato** de la tarea > agregar entrada `ofertasAdjudicadasInput`, tipo **Texto**.
2. **Operaciones** de la tarea > agregar: `payLoadOfertas` **toma el valor de** `ofertasAdjudicadasInput`.
3. El conector `registrarCompromiso` ya usa `return payLoadOfertas` como body: no cambia.

Si prefieren mantener el GET igual que en la lista de tareas, el endpoint ya acepta
`GET /api/emergencies/<id>/offers/?status=adjudicated`; en ese caso, en lugar de los pasos 1 y 2, agregar un
conector GET al inicio de "Registrar Compromiso Nacional" que guarde `bodyAsString` en `payLoadOfertas`.

## 8. Token JWT nuevo antes del compromiso y la liberación (tarea 4)

El token vence a los 60 minutos y entre la validación y el compromiso pasan horas. En **Registrar Compromiso
Nacional** y en **Liberar Recursos**, agregar un conector de **entrada** REST POST **antes** del existente
(con las flechas de orden, que quede primero), igual a `1_obtenerToken`:

| Campo | Valor |
|---|---|
| Nombre | `0_obtenerToken` |
| URL | `urlNacional + "/api/auth/token/"` |
| Content-Type | `application/x-www-form-urlencoded` |
| Body | `"grant_type=client_credentials&client_id=" + nacionalClientId + "&client_secret=" + nacionalClientSecret` |
| Salida | `nationalAccessToken` = script: |

```groovy
import groovy.json.JsonSlurper
return new JsonSlurper().parseText(bodyAsString).access_token.toString()
```

Además, en `registrarCompromiso` > Operaciones de salida: `codigo_compromiso` = salida `status_code`. La pantalla
**Monitoreo** de la app lee esa variable (por la API de Bonita) y avisa si el Sistema Nacional respondió 409 por
falta de stock, que es lo que pasa cuando dos emergencias compiten por el mismo recurso.

## 9. Tareas que no cambian, y cómo las usa la app

| Tarea | Quién la ejecuta desde la app | Contrato que envía la app |
|---|---|---|
| Registrar Emergencia | Operador, al crear la emergencia (ya existía) | ninguno |
| Revisar informacion y desglosar en Lotes de Necesidades | Coordinador, al publicar lotes o al elegir "reabrir" | ninguno |
| Decidir Curso de Accion | Coordinador, pantalla "Decidir curso de acción" | `inputDecision` = `reabrir`, `reformular` o `coberturaParcial` |
| Seleccionar y Adjudicar Ofertas | Operador, pantalla "Adjudicar ofertas" | `ofertasAdjudicadasInput` (sección 7) |
| Monitorear tareas | Coordinador, botón "Iniciar ejecución" | ninguno |
| Recibe notificacion y marca actividades finalizadas | La última ONG que marca sus actividades como finalizadas | ninguno |

- `inputDecision`: la compuerta "Decision que toma el coordinador." solo sale por "Continuar con cobertura parcial"
  cuando el valor es `coberturaParcial`; `reabrir` y `reformular` van por el flujo por defecto al desglose de lotes,
  como ya está modelado.
- Varias ONGs: se decidió **no** usar multi-instancia. La tarea de finalización es una sola; la app registra
  qué ONG terminó y la ejecuta cuando terminaron todas las ONGs adjudicadas. Bonita entonces libera los recursos
  de toda la emergencia (`liberarRecursos` con body `{}`).
- El mapeo de actores (`.conf`) ya es correcto: Operador Municipal -> `operador_municipal`,
  Coordinador Regional -> `coordinador_regional`, Representante ONG -> `representante_ong`. La app ejecuta cada
  tarea con las credenciales de Bonita del usuario logueado, así que cada usuario tiene que existir en la
  organización `RescueSync` desplegada.

## 10. Usuario técnico de la app (tarea 14)

La app usa `BONITA_USERNAME` / `BONITA_PASSWORD` de `app_local/.env` para leer variables de casos (Monitoreo) y
las etapas archivadas de **todos** los casos (métrica 8.2 del dashboard: `GET /API/bpm/archivedFlowNode`). Ese
usuario tiene que tener el perfil **Administrator** en Bonita; con el perfil User solo ve los casos en los que
participó y la métrica sale incompleta.

## 11. Exportar diagramas (tarea 21)

- Proceso: en Studio, con el diagrama abierto, **Archivo > Exportar como imagen** (PNG o SVG) y
  **Archivo > Exportar > BPMN 2.0** para el `.bpmn`.
- Bases de datos: abrir cada base (`rescuesync` en el puerto 5432 y `nacional` en el 5433) con la herramienta
  ERD de pgAdmin o DBeaver y exportar el diagrama.

## 12. Prueba de punta a punta (tarea 18)

Antes de probar: desplegar el proceso con los cambios, `make migrate` en `app_local`, la API nacional levantada
(o en Render) y `tokenInterno` igual a `BONITA_API_TOKEN`. Usar emergencias **nuevas** creadas desde la app: las
del seed tienen casos de Bonita que no avanzaron con ellas.

**A. Camino principal**
1. `operador.municipal` registra una emergencia con ventana de 2 minutos.
2. `coordinador.regional` carga lotes (la emergencia pasa a "Lotes publicados").
3. Dos representantes de ONG cargan ofertas que cubren todo, con CUIT y stock existentes en la API nacional.
4. Vence el temporizador: la emergencia pasa a "Esperando validación" y, al terminar Validacion Externa, a
   "Esperando adjudicación". Las ofertas quedan "Validada (Nacional)" con su rol.
5. El operador entra a la emergencia > "Adjudicar ofertas". Las ONGs ven la notificación.
6. En la API nacional, `GET /api/ongs/<cuit>/` muestra el stock comprometido. Monitoreo muestra HTTP 201.
7. El coordinador hace "Iniciar ejecución". Cada ONG abre su oferta > "Marcar actividades finalizadas".
8. Al finalizar la última, la emergencia queda "Cerrada", el caso termina y el stock nacional se libera.

**B. Cobertura insuficiente**
1. Igual que A, pero con ofertas que no cubren un lote.
2. Al validar, la emergencia pasa a "Esperando decisión del coordinador" y aparece "Decidir Curso de Accion".
3. Probar las tres opciones: "Reabrir" (vuelve a "Lotes publicados" y corre otra ventana), "Reformular" (vuelve
   al desglose para agregar lotes) y "Cobertura parcial" (pasa a la adjudicación).

**C. Dos emergencias por el mismo recurso**
1. Dos emergencias con ofertas de la misma ONG que juntas superan su stock nacional.
2. Adjudicar ambas. La primera se compromete (201); la segunda recibe 409 y Monitoreo lo marca en rojo.
