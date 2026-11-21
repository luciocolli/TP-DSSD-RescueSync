# DSSD 2026 - Grupo 17 - Entrega 5

**RescueSync: Informe final del trabajo integrador** · Grupo N.° 17 · Semana del 19/11/2026

**Integrantes:** Colli Lucio, Dias Lourenco Manuel, García Aragon Alejo, Panelo Tomas, Santa Cruz Joaquín.

## 1. Introducción

RescueSync coordina la respuesta ante desastres naturales a nivel regional. Conecta a los municipios
afectados con un Centro Coordinador Regional, con las ONGs y organismos de rescate, y con un Sistema
Nacional que registra las competencias y los recursos de cada ONG. El objetivo es que la ayuda llegue
rápido, que las ONGs sumen esfuerzos en lugar de duplicarlos, y que un mismo recurso nunca quede
comprometido en dos emergencias a la vez.

La solución tiene tres sistemas: un proceso en **Bonita BPM** que orquesta el ciclo de vida de cada
emergencia, una **aplicación web** (Django + HTMX) donde trabajan los cuatro perfiles de usuario, y una
**API del Sistema Nacional** (Django REST + JWT) desplegada en Render. La sección 4 explica cómo se
comunican.

### 1.1 Decisiones de diseño frente al enunciado

| Tema | Qué decidimos | Por qué |
|---|---|---|
| Zona afectada | Provincia y localidad de una lista oficial (Georef). | Datos normalizados para comparar y agrupar por zona. |
| Ventana de la convocatoria | La define el Operador al registrar la emergencia; Bonita arma su temporizador con ese valor. | Cada desastre tiene su urgencia. |
| Ofertas parciales | Una ONG puede ofrecer parte de un lote; el lote se completa sumando ofertas. | Ninguna ONG suele cubrir sola una necesidad grande. |
| Consorcios entre ONGs | La ONG que carga la oferta asocia a otras ONGs; cada una acepta o rechaza mientras la convocatoria está abierta. La dueña sigue siendo la única responsable. Todas ven en solo lectura las ofertas de las demás. | Pedido de la corrección de la Entrega 2. Nadie queda asociado sin su acuerdo y la ejecución tiene un único responsable. |
| Representantes de ONG | Cada representante pertenece a una única ONG. | Autoría clara y acceso acotado a los datos. |
| Modificar ofertas | Cada edición crea una versión nueva con autor y fecha; al cerrarse la ventana no hay más cambios. | Trazabilidad sin perder historial. |
| Validación no punitiva | El Sistema Nacional clasifica cada oferta como principal, apoyo o no habilitada según certificación y gravedad. También decide si el lote es principal o de apoyo. | Una ONG con menor nivel participa como apoyo ("asignación flexible"). |
| Cobertura insuficiente | El Coordinador decide entre reformular los lotes (nueva convocatoria) o seguir con cobertura parcial. | Caminos alternativos del enunciado con un solo punto de decisión humana. |
| Bloqueo de recursos | Compromiso "todo o nada" con bloqueo de filas: si falta stock no se reserva nada y se informa qué falta. | Nunca se asigna más de lo que existe. |
| Identidad | Los mismos usuarios existen en Bonita y en la app; las tareas se ejecutan con el usuario de la app. | Una identidad por persona y trazabilidad de cada paso. |
| Doble carga | Las tareas de Bonita con formulario en la app se completan solas al guardarlo. | El usuario carga los datos una sola vez. |
| Disponibilidad | Si Bonita no responde, la app guarda igual y registra el error para reintentar. | Una caída no impide registrar emergencias. |
| Autenticación entre sistemas | Bonita usa JWT de cliente de sistema ante el Sistema Nacional; la app solo acepta a Bonita con un token compartido. | Cada canal tiene su credencial; solo Bonita puede comprometer y liberar recursos. |

## 2. Aplicación web

### 2.1 Perfiles

| Perfil | Responsabilidad |
|---|---|
| Operador Municipal | Registra la emergencia de su municipio y adjudica las ofertas validadas. |
| Centro Coordinador Regional | Desglosa la emergencia en lotes, decide ante cobertura insuficiente y monitorea la ejecución. |
| Representante de ONG | Carga y versiona ofertas, arma consorcios, gestiona el inventario de su ONG y marca el fin de sus actividades. |
| Auditor / Directivo | Consulta en modo lectura las emergencias y el dashboard gerencial. |

### 2.2 Formularios y pantallas

La interfaz se adapta al perfil (RBAC) y al estado de la emergencia. Entre paréntesis, el caso de uso
(sección 3).

* **Login y alta de cuenta:** usuario y contraseña validados contra Bonita; muestra la ONG del usuario.
* **Registro de emergencia (CU01):** provincia y localidad, tipo de desastre, gravedad, descripción y
  duración de la convocatoria. Guarda en PostgreSQL e instancia el caso en Bonita.
* **Desglose en lotes (CU02):** carga uno o varios lotes (recurso y cantidad) y publica la convocatoria,
  lo que avisa a todas las ONGs activas.
* **Ofertas y consorcio (CU03 a CU05, CU16):** oferta total o parcial por lote, edición con versiones,
  retiro, panel de solo lectura con las ofertas de otras ONGs y asociación de ONGs al consorcio. Las
  invitadas responden desde su listado o desde la notificación.
* **Decisión ante cobertura insuficiente (CU07):** muestra la cobertura de cada lote y permite reformular
  los lotes o continuar con cobertura parcial.
* **Adjudicación (CU08):** ofertas validadas con su rol (principal o apoyo); exige al menos una oferta por
  lote y, si el Sistema Nacional no pudo reservar, muestra qué faltó.
* **Notificaciones:** convocatorias nuevas, invitaciones a consorcio y resultado de la adjudicación.
* **Monitoreo y cierre (CU10, CU11):** inicio de la ejecución, avance por ONG y fin de actividades.
* **Inventario de la ONG (CU15)** y **dashboard (CU13)** con exportación CSV o JSON (sección 8).

### 2.3 Arquitectura y modelo de datos local

La app sigue una arquitectura en capas: vistas (endpoints HTTP y fragmentos HTMX), servicios de
integración (cliente REST de Bonita con la sesión del usuario y endpoints internos protegidos por token)
y persistencia en PostgreSQL 16. La base local guarda solo datos de negocio; las ofertas y sus versiones
existen únicamente acá.

```mermaid
erDiagram
    Province ||--o{ Locality : tiene
    Municipality ||--o{ User : emplea
    ONG |o--o{ User : representa
    Municipality ||--o{ Emergency : registra
    Locality ||--o{ Emergency : ubica
    Emergency ||--o{ Lot : "se desglosa en"
    Emergency ||--o| ProcessInstance : "caso Bonita"
    Lot ||--o{ Offer : recibe
    ONG ||--o{ Offer : carga
    Offer ||--o{ OfferVersion : versiona
    Offer ||--o{ OfferPartner : consorcio
    ONG ||--o{ OfferPartner : "se asocia"
    ONG ||--o{ Certification : posee
    ONG ||--o{ InventoryItem : declara
    ONG ||--o{ Notification : recibe
```

## 3. Casos de uso

```mermaid
flowchart LR
    subgraph OP["Operador Municipal"]
        direction TB
        CU01(["CU01 Registrar emergencia"]) ~~~ CU08(["CU08 Adjudicar ofertas<br/>(incluye CU09)"])
    end
    subgraph CO["Centro Coordinador"]
        direction TB
        CU02(["CU02 Desglosar en lotes"]) ~~~ CU07(["CU07 Decidir curso de acción"]) ~~~ CU10(["CU10 Monitorear ejecución"]) ~~~ CU13(["CU13 Consultar indicadores"])
    end
    subgraph ONG["Representante de ONG"]
        direction TB
        CU03(["CU03 Cargar oferta"]) ~~~ CU04(["CU04 Modificar oferta"]) ~~~ CU05(["CU05 Ver ofertas de otras ONGs"]) ~~~ CU16(["CU16 Responder invitación"]) ~~~ CU11(["CU11 Marcar fin de actividades<br/>(incluye CU12)"]) ~~~ CU14(["CU14 Registrar ONG"]) ~~~ CU15(["CU15 Gestionar inventario"])
    end
    subgraph SIS["Bonita y Sistema Nacional"]
        direction TB
        CU06(["CU06 Cerrar convocatoria y validar"]) ~~~ CU09(["CU09 Comprometer recursos"]) ~~~ CU12(["CU12 Liberar recursos"])
    end
    subgraph AU["Auditor / Directivo"]
        direction TB
        CU13b(["CU13 Consultar indicadores"])
    end
    OP ~~~ CO ~~~ ONG ~~~ SIS ~~~ AU
```

| ID | Caso de uso | Descripción |
|---|---|---|
| CU01 | Registrar emergencia | Tipo, gravedad, zona, descripción y duración de la convocatoria. Inicia el caso en Bonita. |
| CU02 | Desglosar en lotes y publicar | Divide la emergencia en lotes cuantificados; cada ONG recibe una notificación con la convocatoria. |
| CU03 | Cargar oferta | Ofrece una cantidad de un recurso para un lote, total o parcial. |
| CU04 | Modificar oferta | Edita o retira la oferta dentro de la ventana; cada cambio es una versión nueva. |
| CU05 | Ver ofertas de otras ONGs | Solo lectura de lo que ofrecen las demás en la emergencia, para no repetir recursos. |
| CU06 | Cerrar convocatoria y validar | Al vencer el plazo, Bonita pide las ofertas, el Sistema Nacional las evalúa y la app marca cada una como principal, apoyo o rechazada, con sus motivos. |
| CU07 | Decidir curso de acción | Ante cobertura insuficiente, reformular los lotes o continuar con cobertura parcial. |
| CU08 | Adjudicar ofertas | Elige las ofertas validadas; cada ONG es notificada. Si no hay stock, vuelve a adjudicar viendo qué faltó. |
| CU09 | Comprometer recursos | El Sistema Nacional reserva el stock adjudicado. |
| CU10 | Monitorear ejecución | Inicia la ejecución y sigue el avance por ONG y el resultado del compromiso. |
| CU11 | Marcar fin de actividades | Cuando terminan todas las ONGs adjudicadas, la emergencia se cierra. |
| CU12 | Liberar recursos | El Sistema Nacional devuelve el stock comprometido. |
| CU13 | Consultar indicadores | Dashboard de la sección 8 con exportación CSV o JSON. |
| CU14 | Registrar ONG | Alta en el Sistema Nacional con certificaciones y stock; queda pendiente de habilitación. |
| CU15 | Gestionar inventario | Alta, edición y baja de los recursos de la ONG (base de la métrica 8.4). |
| CU16 | Responder invitación | Acepta o rechaza el consorcio antes del cierre; si no responde, la invitación vence. |

## 4. Arquitectura final

```mermaid
flowchart LR
    U["Operador, Coordinador,<br/>ONG, Auditor"]
    subgraph Local["Entorno local"]
        WEB["App web<br/>Django + HTMX"]
        DBL[("PostgreSQL 16<br/>rescuesync")]
        BON["Bonita BPM<br/>motor + REST API"]
    end
    subgraph Cloud["Cloud (Render)"]
        NAC["API Sistema Nacional<br/>Django REST + JWT<br/>Docker + gunicorn"]
        DBN[("PostgreSQL 16<br/>nacional")]
    end
    U -->|HTTP, navegador| WEB
    WEB --- DBL
    WEB -->|"REST /bonita/API: instanciar caso,<br/>ejecutar tareas, leer casos"| BON
    BON -->|"GET offers, POST validation,<br/>POST commitment (X-Internal-Token)"| WEB
    BON -->|"token, validations, commitments,<br/>release (Bearer JWT)"| NAC
    NAC --- DBN
```

* **Aplicación web:** capa de presentación y de negocio. Tiene los formularios, el RBAC, el historial de
  ofertas y el dashboard. Es cliente de Bonita (inicia casos y avanza tareas con la sesión del usuario) y
  servidor para Bonita (tres servicios internos: ofertas al vencer el plazo, resultado de la validación y
  resultado del compromiso).
* **PostgreSQL local:** exclusiva de la app (sección 2.3).
* **Bonita BPM:** orquesta el orden de las etapas, los responsables y el temporizador. Solo guarda lo
  necesario para el caso (id de emergencia, duración, token y resultados). Es el único que habla con el
  Sistema Nacional, mediante conectores REST.
* **API del Sistema Nacional:** valida ofertas por nivel de competencia, compromete recursos con
  `SELECT ... FOR UPDATE` y los libera al cierre. Las operaciones que cambian stock solo las puede hacer
  un cliente de sistema (Bonita). Documentada con Swagger.
* **PostgreSQL nacional:** ONGs, certificaciones, stock y compromisos. El bloqueo de filas evita que dos
  emergencias reserven el mismo recurso.

| Canal | Inicia | Para qué | Autenticación |
|---|---|---|---|
| Usuario a app | Usuario | Usar el sistema | Usuario y contraseña (contra Bonita) |
| App a Bonita | App | Iniciar casos, avanzar tareas, leer datos para métricas | Sesión Bonita del usuario |
| Bonita a app | Bonita | Pedir ofertas e informar validación y compromiso | Token interno compartido |
| Bonita a Sistema Nacional | Bonita | Validar, comprometer y liberar | JWT de cliente de sistema |

La app y el Sistema Nacional **no se comunican entre sí**: todo pasa por Bonita, así cada sistema se puede
redesplegar sin tocar a los otros mientras se respeten los contratos de los mensajes.

## 5. Proceso BPM

<div style="border:2px dashed #999;height:10cm;display:flex;align-items:center;justify-content:center;color:#777;margin:.4em 0">[Insertar el diagrama exportado de Bonita Studio]</div>

1. **Registro.** El Operador registra la emergencia; la app inicia el caso con el id y la duración.
2. **Desglose y publicación.** El Coordinador divide la emergencia en lotes; una tarea de servicio
   publica la convocatoria.
3. **Convocatoria.** Las ONGs cargan ofertas. Un temporizador de borde interrumpible sobre la tarea
   (`duracion_minutos * 60 * 1000` ms, 60 minutos por defecto) corta la carga al vencer.
4. **Recolección y validación.** Una tarea de servicio pide las ofertas a la app; "Validación Externa"
   obtiene un JWT y las envía al Sistema Nacional, y reenvía el resultado a la app.
5. **Cobertura.** Si los lotes quedan cubiertos, sigue el Operador. Si no, el Coordinador elige reformular
   (se borran los lotes y sus ofertas y se abre una nueva convocatoria) o continuar con cobertura parcial.
6. **Adjudicación y compromiso.** El Operador elige las ofertas; "Registrar Compromiso Nacional" reserva
   los recursos. Con 200 o 201 se pasa a la ejecución; con otro código (409 por falta de stock) se vuelve a
   adjudicar viendo qué faltó.
7. **Ejecución y cierre.** El Coordinador monitorea; las ONGs marcan el fin de sus actividades y "Liberar
   Recursos" devuelve el stock.

**Parámetros:** `urlAppLocal`, `tokenInterno` (igual a `BONITA_API_TOKEN` de la app), `urlNacional`,
`nacionalClientId` y `nacionalClientSecret`.
**Variables:** `emergencia_id` y `duracion_minutos` (del contrato de instanciación),
`json_ofertas_consolidadas`, `nationalAccessToken` (se renueva antes de cada llamada, vence a los 60
minutos), `json_validacion`, `lotes_cubiertos`, `opcionElegida`, `payLoadOfertas`, `json_compromiso` y
`codigo_compromiso`.
**Contratos:** instanciación (`emergencia_id_input`, `duracion_minutos_input`), "Decidir Curso de
Acción" (`inputDecision`) y "Seleccionar y Adjudicar Ofertas" (`ofertasAdjudicadasInput`, JSON).

| Tarea de servicio | Conector y llamada | Entrada | Salida |
|---|---|---|---|
| Solicitar Listado Consolidado | `GET {urlAppLocal}/api/emergencies/{id}/offers/` | - | `json_ofertas_consolidadas` |
| Validación Externa | `POST {urlNacional}/api/validations/` | `json_ofertas_consolidadas` | `json_validacion`, `lotes_cubiertos` |
| Validación Externa (salida) | `POST {urlAppLocal}/api/emergencies/{id}/validation/` | `json_validacion` | - |
| Registrar Compromiso Nacional | `POST {urlNacional}/api/emergencies/{id}/commitments/` | `payLoadOfertas` | `json_compromiso`, `codigo_compromiso` |
| Registrar Compromiso (salida) | `POST {urlAppLocal}/api/emergencies/{id}/commitment/` | `{status_code, body}` | - |
| Liberar Recursos | `POST {urlNacional}/api/emergencies/{id}/release/` | `{}` | - |

Cada tarea que llama al Sistema Nacional pide antes un JWT con `POST {urlNacional}/api/auth/token/`
(`nationalAccessToken`); las llamadas a la app llevan el header `X-Internal-Token`.

**Compuertas:** "Evaluar Cobertura de Lotes" (`lotes_cubiertos == true` va a adjudicar; si no, a decidir),
"Decisión del coordinador" (`coberturaParcial` va a adjudicar; si no, al desglose) y "Evaluar compromiso de
los recursos" (200 o 201 va a monitorear; si no, a adjudicar). Las salidas por defecto devuelven el caso a
una persona en lugar de dejarlo trabado ante un valor nulo.

## 6. Web services desarrollados

Todos intercambian JSON, salvo el pedido de token (formulario OAuth2).

### 6.1 API del Sistema Nacional (Render, Swagger en `/api/docs/`)

| Servicio | Método y ruta | Entradas | Salidas y funcionalidad |
|---|---|---|---|
| Token de sistema | `POST /api/auth/token/` | `grant_type=client_credentials`, `client_id`, `client_secret` | `access_token` JWT (3600 s). Autentica a Bonita. |
| Login de administrador | `POST /api/auth/login/` | `username`, `password` | `access` JWT. Solo superusuarios. |
| Registrar ONG | `POST /api/ongs/register/` | CUIT, nombre, email, certificaciones y recursos | ONG con `is_enabled: false`, pendiente de habilitación. |
| Listar ONGs | `GET /api/ongs/` | Filtro `enabled` | ONGs habilitadas (un cliente de sistema ve también las pendientes). |
| Detalle de ONG | `GET /api/ongs/{cuit}/` | CUIT | Certificaciones con vigencia y stock total, comprometido y disponible. |
| Certificaciones | `GET /api/certifications/` | Filtros: ONG, recurso, vigencia | Catálogo de competencias con nivel y vigencia. |
| Disponibilidad | `GET /api/resources/availability/` | Filtro por recurso | Total, comprometido y disponible por recurso en el país. |
| Validar ofertas | `POST /api/validations/` | Emergencia (id, gravedad), lotes y ofertas | Por oferta: `primary`, `support` o `not_enabled`, cantidad habilitada y motivos; por lote: cubierto; `all_lots_covered`. No modifica datos. |
| Comprometer | `POST /api/emergencies/{id}/commitments/` | Ofertas adjudicadas | `201` creados, `200` si ya existían, `409` con faltantes. Todo o nada con bloqueo de filas; idempotente. |
| Liberar | `POST /api/emergencies/{id}/release/` | Opcional: CUIT de una ONG | Compromisos y unidades liberadas. Idempotente. |

El catálogo exige un JWT válido; validar, comprometer y liberar exigen un cliente de sistema. Token, login
y registro tienen límite de pedidos.

### 6.2 Servicios internos de la aplicación web (header `X-Internal-Token`)

| Servicio | Método y ruta | Entradas | Salidas y funcionalidad |
|---|---|---|---|
| Listado consolidado | `GET /api/emergencies/{id}/offers/` | Filtro opcional por estado | Emergencia, lotes y ofertas (ONG, CUIT, `partner_tax_ids`, cantidad, versión). Cierra la convocatoria y vence las invitaciones sin responder. Es el cuerpo de la validación; con solo las adjudicadas, el del compromiso. |
| Resultado de la validación | `POST /api/emergencies/{id}/validation/` | Respuesta nacional | Marca cada oferta como validada o rechazada y deja la emergencia esperando decisión o adjudicación. Idempotente. |
| Resultado del compromiso | `POST /api/emergencies/{id}/commitment/` | `status_code` y `body` | Con 200 o 201 la emergencia sigue adjudicada; si no, vuelve a adjudicación, guarda los faltantes y avisa a las ONGs. |

## 7. Interacción entre componentes

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "messageMargin": 14, "boxMargin": 4}}}%%
sequenceDiagram
    autonumber
    actor OP as Operador
    actor CO as Coordinador
    actor ONG as ONG
    participant APP as App local
    participant BON as Bonita
    participant NAC as API Nacional
    OP->>APP: registra emergencia
    APP->>BON: instancia caso y ejecuta "Registrar Emergencia"
    CO->>APP: carga lotes
    APP->>BON: ejecuta desglose, Bonita publica y arma el timer
    ONG->>APP: ofertas y versiones
    Note over BON: vence el temporizador
    BON->>APP: GET offers (cierra la ventana)
    BON->>NAC: auth/token y POST validations
    NAC-->>BON: rol por oferta, all_lots_covered
    BON->>APP: POST validation
    opt lotes no cubiertos
        CO->>BON: "Decidir Curso de Acción"
    end
    loop hasta reservar los recursos
        OP->>BON: "Seleccionar y Adjudicar Ofertas"
        BON->>NAC: auth/token y POST commitments (FOR UPDATE)
        NAC-->>BON: 201 o 409 con faltantes
        BON->>APP: POST commitment
    end
    CO->>BON: "Monitorear tareas"
    ONG->>BON: marca fin de actividades
    BON->>NAC: POST release
```

La app es donde trabajan las personas y se guardan las ofertas; Bonita marca los tiempos y lleva el caso
de una etapa a la siguiente; el Sistema Nacional valida a las ONGs y cuida que los recursos no se asignen
dos veces. Las personas nunca hablan directo con Bonita: la app ejecuta cada tarea en su nombre.

## 8. Métricas para la toma de decisiones

Cinco métricas, una por integrante, que responden si la ayuda **alcanza**, si **llega a tiempo** y si la
red es **sostenible**. La 8.2 y la 8.5 cruzan las emergencias de la base local con las tareas archivadas
que devuelve la API de Bonita (una sola consulta para ambas). Todas se exportan en CSV o JSON desde
`/dashboard/export/`.

| Métrica | Cálculo y datos que devuelve | Fuente | Decisiones que habilita y alerta |
|---|---|---|---|
| 8.1 Cobertura al cierre de la convocatoria | Unidades habilitadas por el Sistema Nacional / unidades requeridas. Devuelve el total y, por recurso y por gravedad, requerido, habilitado y %. Barras por recurso. | App (lotes, ofertas y validación nacional) | Recurso siempre por debajo del 100 %: convocar o certificar ONGs, convenios con otros organismos; cobertura baja en general: alargar la ventana. Alerta: menos del 80 % en un recurso durante el mes. |
| 8.2 Tiempo promedio por etapa | Horas promedio de cada etapa (desglose, convocatoria, validación, decisión, adjudicación, ejecución) y de registro a adjudicación, con la cantidad de casos. Barras horizontales. | API de Bonita cruzada con la app | Cuellos de botella: sumar personal al Centro Coordinador, capacitar municipios, ajustar la ventana por gravedad. Alerta: más de 24 h de registro a adjudicación en una emergencia crítica. |
| 8.3 Resolución en red | Emergencias adjudicadas con 2 o más ONGs (dueñas y asociadas que aceptaron) / adjudicadas, y participación de cada ONG en las unidades. Indicador y torta. | App | Red frágil si una ONG concentra la ayuda: promover la participación y contactar a las ONGs que participan poco. Alerta: una ONG con más del 50 % de las unidades del mes. |
| 8.4 Uso de los recursos de la red | Unidades adjudicadas en emergencias abiertas / inventario de las ONGs activas, por recurso, y unidades movilizadas en el mes. Barras con semáforo. | App (inventario y ofertas adjudicadas) | Recurso saturado: pedir a otras regiones, priorizar por gravedad o acelerar cierres. Alerta: más del 75 % comprometido. |
| 8.5 Reprocesos del proceso | Sobre las emergencias que llegaron a adjudicar: % camino directo, % con decisión del Coordinador y % readjudicadas por falta de stock, en total y por gravedad. Barras agrupadas. | API de Bonita cruzada con la app | Muchas decisiones: lotes mal dimensionados, ventana corta o faltan ONGs; muchas readjudicaciones: competencia por stock, priorizar o certificar ONGs. Alerta: más del 30 % de las críticas del mes con reproceso. |
