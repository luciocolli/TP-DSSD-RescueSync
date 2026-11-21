# DSSD 2026 - Grupo 17 - Entrega 5

**RescueSync: Informe final del trabajo integrador** - **Grupo N.° 17** - Semana del 19/11/2026

## Integrantes 

Colli Lucio,  Dias Lourenco Manuel,  García Aragon Alejo, Panelo Tomas y Santa Cruz Joaquín 

## 1. Introducción

RescueSync es una plataforma que coordina la respuesta ante desastres naturales a nivel regional. Conecta
a los municipios afectados con un Centro Coordinador Regional, con las ONGs y organismos de rescate, y con
un Sistema Nacional que lleva el registro de las competencias y los recursos de cada ONG. El objetivo es
que la ayuda llegue rápido, que las ONGs puedan sumar esfuerzos en lugar de duplicarlos, y que un mismo
recurso nunca quede comprometido en dos emergencias a la vez.

La solución se compone de tres sistemas que trabajan juntos: un proceso en **Bonita BPM** que orquesta el
ciclo de vida de cada emergencia, una **aplicación web** donde trabajan los cuatro perfiles de usuario, y
una **API del Sistema Nacional** desplegada en el cloud. La sección 4 explica el rol de cada uno y cómo
se comunican.

Este informe documenta las decisiones de diseño que tomamos frente al enunciado, los casos de uso, la
arquitectura, el proceso de negocio, los web services desarrollados y las métricas propuestas para la
toma de decisiones.

### 1.1 Decisiones de diseño frente al enunciado

Estas son las decisiones que tomamos y por qué.

| Tema del enunciado | Qué decidimos | Por qué |
|---|---|---|
| **Zona afectada** de la emergencia | Se elige provincia y localidad de una lista oficial, en lugar de escribirla a mano. | Los datos quedan normalizados: se pueden comparar emergencias por zona y agruparlas en los reportes. |
| **Ventana de tiempo** de la convocatoria | La define el Operador Municipal al registrar cada emergencia, y Bonita la usa para armar su temporizador. | Cada desastre tiene su urgencia. Un incendio no puede esperar lo mismo que una inundación lenta. |
| **Ofertas parciales** | Una ONG puede ofrecer solo una parte de lo que pide un lote. El lote se completa sumando ofertas. | Es lo habitual en una emergencia real: ninguna ONG suele cubrir sola una necesidad grande. |
| **Consorcios entre ONGs** | La ONG que carga la oferta puede asociar a otras ONGs desde el mismo formulario. Cada ONG asociada recibe una invitación y la acepta o la rechaza mientras la convocatoria está abierta; las que no respondieron a tiempo no se tienen en cuenta. La ONG que carga la oferta sigue siendo la responsable de todo (editarla, recibir la adjudicación y marcar el fin de las actividades). Además, cada ONG ve en solo lectura lo que ofrecen las demás en la misma emergencia. | La aceptación evita asociar a una ONG sin su acuerdo, y un único responsable mantiene simple la ejecución y el cierre. El Sistema Nacional suma el stock y la mejor certificación de las ONGs asociadas al validar y al comprometer. |
| **Representantes de ONG** | Cada representante pertenece a una única ONG. | Queda claro quién es el autor de cada oferta y qué datos puede ver cada usuario. |
| **Modificar ofertas** dentro de la ventana | Cada edición genera una nueva versión y se guarda la anterior, con autor y fecha. Al cerrarse la ventana, no se aceptan más cambios. | Trazabilidad completa de qué se ofreció y cuándo, sin perder el historial. |
| **Validación externa no punitiva** | El Sistema Nacional clasifica cada oferta como responsable principal, apoyo secundario o no habilitada, según el nivel de certificación de la ONG y la gravedad de la emergencia. | Una ONG con menor nivel no queda afuera: participa como apoyo. Es la "asignación flexible" que pide el enunciado. |
| **Lote principal o de apoyo** | No lo decide el Coordinador al crear el lote: lo define el Sistema Nacional al validar cada oferta. | Quien conoce las competencias de cada ONG es el Sistema Nacional, no el Coordinador. |
| **Cobertura insuficiente** | Si al vencer el plazo los lotes no quedan cubiertos, el Coordinador decide entre reformular los lotes (lo que vuelve a abrir la convocatoria) o seguir con cobertura parcial. | Son los caminos alternativos que pide el enunciado, con un solo punto de decisión humana. |
| **Bloqueo de recursos** | El compromiso es "todo o nada": si a una oferta adjudicada le falta stock, no se reserva nada y se informa qué falta. Si dos emergencias piden el mismo recurso a la vez, se atienden de a una. | Evita compromisos a medias y garantiza que nunca se asigne más de lo que existe. |
| **Identidad de los usuarios** | Los mismos usuarios y contraseñas existen en Bonita y en la aplicación web, y las tareas de Bonita se ejecutan con el usuario que está usando la aplicación. | Una sola identidad por persona y trazabilidad de quién hizo cada paso del proceso. |
| **Doble carga de datos** | Las tareas de Bonita que ya tienen su formulario en la aplicación (registrar la emergencia y desglosar lotes) se completan automáticamente cuando se guarda ese formulario. | El usuario carga los datos una sola vez. |
| **Disponibilidad** | Si Bonita no responde, la aplicación igual guarda los datos y registra el error para reintentar. | La caída de un sistema no impide que los municipios registren emergencias. |
| **Autenticación entre sistemas** | Bonita se identifica ante el Sistema Nacional como un cliente de sistema con JWT. La aplicación web solo acepta pedidos de Bonita que traen un token compartido. | Cada canal entre sistemas tiene su propia credencial, y solo Bonita puede validar, comprometer y liberar recursos. |

---

## 2. Problema y alcance

### 2.1 Tareas del proceso


| # | Tarea | Actor | Componente responsable |
|---|---|---|---|
| 1 | Registro de emergencia (gravedad, zona, descripción) | Operador Municipal | App local + Bonita |
| 2 | Generación de lotes de necesidades y publicación | Centro Coordinador Regional | App local + Bonita |
| 3 | Convocatoria y ofertas colaborativas dentro de una ventana de tiempo | Representante de ONG | App local + Bonita |
| 4 | Validación externa y asignación flexible | Sistema Nacional | Bonita + API Nacional |
| 5 | Adjudicación y notificación | Operador Municipal | App local + Bonita |
| 6 | Compromiso nacional de recursos | Sistema Nacional | Bonita + API Nacional |
| 7 | Ejecución, finalización y cierre bilateral | Coordinador y ONGs | App local + Bonita + API Nacional |


### 2.2 Actores y perfiles

| Perfil | Responsabilidad en el negocio |
|---|---|
| Operador Municipal | Registra la emergencia de su municipio y elige las ofertas validadas que mejor cubren sus necesidades. |
| Centro Coordinador Regional | Revisa la alerta, la desglosa en lotes, decide qué hacer si la cobertura es insuficiente y monitorea la ejecución. |
| Representante de ONG | Carga y actualiza las ofertas de su ONG dentro de la ventana, colabora con otras ONGs en la misma emergencia y marca sus actividades como finalizadas. |
| Auditor / Directivo | Consulta en modo lectura el estado de las emergencias y los indicadores del dashboard. |
| Sistema Nacional | Habilita ONGs, certifica competencias y lleva el stock comprometido a nivel país. |


### 2.3 Formularios de la aplicación web

La aplicación web (construida con **Django + HTMX**) organiza su interfaz según el perfil autenticado y el estado de cada emergencia:

* **Inicio de sesión y perfil de usuario:** Autenticación por usuario y contraseña vinculados con Bonita, aplicando control de acceso basado en roles (RBAC) y mostrando la ONG asociada cuando corresponde.
* **Formulario de registro de emergencia (`Operador Municipal`):** Permite seleccionar provincia y localidad normalizadas, tipo de desastre, nivel de gravedad, descripción y duración de la convocatoria en minutos. Al guardar, persiste la emergencia en PostgreSQL local e instancia el caso en Bonita.
* **Formulario de desglose en lotes y publicación (`Centro Coordinador Regional`):** Muestra la emergencia activa y permite crear, editar o eliminar lotes cuantificados por tipo de recurso y cantidad requerida, disparando la publicación de la convocatoria y el inicio del temporizador en Bonita.
* **Formulario de gestión de ofertas y consorcio (`Representante de ONG`):** Permite cargar ofertas parciales o totales por lote, editar ofertas vigentes generando nuevas versiones trazables con autor y fecha mientras la ventana esté abierta, consultar en modo lectura las ofertas de otras ONGs de la misma emergencia y asociar a otras ONGs a la oferta (consorcio). Las ONGs invitadas aceptan o rechazan la invitación desde su listado de ofertas o desde la notificación.
* **Formulario de decisión ante cobertura insuficiente (`Centro Coordinador Regional`):** Se habilita cuando al vencer el temporizador la validación indica que no todos los lotes quedaron cubiertos; permite elegir entre reformular los lotes (reabriendo convocatoria) o continuar con cobertura parcial.
* **Formulario de selección y adjudicación de ofertas (`Operador Municipal`):** Presenta las ofertas validadas por el Sistema Nacional (con su clasificación de rol/habilitación y cobertura) para seleccionar las que se adjudican y notificar a las ONGs.
* **Panel de seguimiento, cierre de actividades y dashboard (`Coordinador`, `ONG` y `Auditor / Directivo`):** Permite monitorear el despliegue, registrar la finalización de actividades por ONG para liberar recursos y visualizar el dashboard gerencial (Sección 7).

### 2.4 Arquitectura de la aplicación web y modelo de base de datos local

La aplicación web sigue una arquitectura en capas sobre **Django + HTMX**, separando vistas/controladores (endpoints HTTP y fragmentos HTMX), lógica de negocio/integración (clientes REST hacia Bonita con sesión del usuario y token interno para el callback de ofertas) y persistencia sobre **PostgreSQL 16** (`rescuesync`).

El **modelo de base de datos local** almacena exclusivamente los datos operativos y de negocio de la red regional y el historial de ofertas:

* **Identidad y geografía (accounts, geo)**: User, Municipality, Province y Locality.
* **Emergencias y planificación (emergencies)**: Emergency y Lot (lotes de necesidades cuantificados por emergencia).
* **Ofertas, versiones, consorcios y avisos (offers)**: Offer, OfferVersion (historial de versiones de cada oferta), OfferPartner (ONGs invitadas al consorcio de una oferta, con su estado de invitación: pendiente, aceptada, rechazada o vencida) y Notification.
* **Organizaciones e inventario local (organizations)**: ONG, Certification e InventoryItem.
* **Integración con el motor (bonita)**: ProcessInstance (seguimiento de la instancia del proceso asociada).

<img src="img/erd-rescuesync.png" alt="Diagrama entidad-relación de la base local rescuesync" width="100%">

*Diagrama entidad-relación de la base local `rescuesync`.*

---

## 3. Casos de uso

### 3.1 Diagrama de casos de uso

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

### 3.2 Resumen de casos de uso

| ID | Caso de uso | Actor principal | Descripción |
|---|---|---|---|
| CU01 | Registrar emergencia | Operador Municipal | Carga tipo de desastre, gravedad, zona, descripción y duración de la convocatoria. Se inicia el proceso en Bonita. |
| CU02 | Desglosar en lotes y publicar | Centro Coordinador | Divide la emergencia en lotes de necesidades cuantificados y publica la convocatoria. |
| CU03 | Cargar oferta de ayuda | Representante de ONG | Al publicarse los lotes, cada ONG recibe en la aplicación una notificación con la convocatoria (emergencia, gravedad, lotes y plazo). Ofrece una cantidad de un recurso para un lote, total o parcial, y puede asociar a otras ONGs a la oferta (consorcio), que reciben una invitación (CU16). |
| CU04 | Modificar oferta | Representante de ONG | Actualiza su oferta dentro de la ventana. Cada cambio genera una nueva versión. Mientras la ventana siga abierta también puede retirarla, y el retiro queda como una versión más. |
| CU05 | Ver ofertas de otras ONGs | Representante de ONG | Consulta en solo lectura lo que ofrecen las otras ONGs en la misma emergencia, con las ONGs asociadas a cada oferta, para coordinarse y no repetir recursos. |
| CU06 | Cerrar convocatoria y validar ofertas | Bonita (temporizador) | Al vencer el plazo, Bonita pide las ofertas a la aplicación, que deja de aceptar cambios, y el Sistema Nacional las evalúa por nivel de competencia. Bonita le informa el resultado a la aplicación, que marca cada oferta como validada (principal o de apoyo) o rechazada, con sus motivos. |
| CU07 | Decidir curso de acción | Centro Coordinador | Ante cobertura insuficiente, ve la cobertura de cada lote y elige reformular los lotes o continuar con cobertura parcial. |
| CU08 | Adjudicar ofertas | Operador Municipal | Elige, entre las ofertas validadas, las que mejor cubren sus necesidades. Cada ONG recibe en la aplicación una notificación que indica si su oferta fue seleccionada. Si el Sistema Nacional no puede reservar los recursos, el operador vuelve a adjudicar viendo qué faltó. |
| CU09 | Comprometer recursos | Sistema Nacional | Reserva el stock de las ofertas adjudicadas para que no se use en otra emergencia. |
| CU10 | Monitorear ejecución | Centro Coordinador | Inicia la ejecución y sigue, por ONG, el avance del despliegue y el resultado del compromiso nacional. |
| CU11 | Marcar actividades finalizadas | Representante de ONG | Informa que su ONG terminó su trabajo en la emergencia. Cuando terminan todas las ONGs adjudicadas, la emergencia se cierra y se liberan los recursos. |
| CU12 | Liberar recursos | Sistema Nacional | Devuelve el stock comprometido para que quede disponible en otras emergencias. |
| CU13 | Consultar indicadores | Auditor / Directivo, Coordinador | Revisa el dashboard con las métricas del proceso (sección 7) en gráficos interactivos y exporta los datos en CSV o JSON. |
| CU14 | Registrar ONG en el Sistema Nacional | Representante de ONG | Da de alta su ONG con certificaciones y stock. Queda pendiente hasta que un administrador nacional la habilita. |
| CU15 | Gestionar inventario | Representante de ONG | Da de alta, edita y elimina los recursos disponibles de su ONG. Es la base de la métrica 7.4. |
| CU16 | Responder invitación a consorcio | Representante de ONG | Cuando otra ONG la asocia a su oferta, recibe una notificación y acepta o rechaza mientras la convocatoria está abierta. Si no responde antes del cierre, la invitación vence y no se la tiene en cuenta. Solo las ONGs que aceptaron se envían al Sistema Nacional junto con la oferta. |


## 4. Arquitectura final

### 4.1 Diagrama de componentes

```mermaid
flowchart LR
    subgraph Usuarios
        OP[Operador Municipal]
        CO[Centro Coordinador]
        ONG[Representante de ONG]
        AU[Auditor / Directivo]
    end

    subgraph Local["Entorno local"]
        WEB["App web local<br/>Django + HTMX<br/>:8000"]
        DBL[("PostgreSQL 16<br/>rescuesync<br/>:5432")]
        BON["Bonita BPM<br/>motor + REST API<br/>:8080"]
    end

    subgraph Cloud["Cloud (Render)"]
        NAC["API Sistema Nacional<br/>Django REST + JWT<br/>Docker + gunicorn"]
        DBN[("PostgreSQL 16<br/>nacional")]
    end

    OP & CO & ONG & AU -->|HTTPS, navegador| WEB
    WEB --- DBL
    WEB -->|"REST /bonita/API<br/>instanciar caso, ejecutar tareas"| BON
    BON -->|"GET /api/emergencies/id/offers/<br/>X-Internal-Token"| WEB
    BON -->|"POST auth/token, validations,<br/>commitments, release<br/>Bearer JWT"| NAC
    NAC --- DBN
```

### 4.2 Explicación de la arquitectura

La arquitectura se divide en dos zonas. En el **entorno local** están los sistemas que usa la red
regional todos los días: la aplicación web, su base de datos y el motor de procesos Bonita. En el
**cloud** está el Sistema Nacional, que es un servicio externo e independiente, con su propia base de
datos. Cada componente tiene una sola responsabilidad.

**Usuarios.** Los cuatro perfiles (Operador Municipal, Centro Coordinador, Representante de ONG y
Auditor) trabajan solo desde el navegador y solo contra la aplicación web. Nunca usan Bonita ni el
Sistema Nacional de forma directa: la aplicación es la única puerta de entrada.

**Aplicación web local (Django + HTMX).** Es la capa de presentación y de negocio. Tiene los formularios
de cada etapa (emergencias, lotes, ofertas), controla qué puede hacer y ver cada perfil (RBAC), lleva el
historial de versiones de las ofertas y muestra el dashboard. Cumple dos papeles en la integración:

- Es **cliente de Bonita**: cuando un usuario completa un paso (registra una emergencia o publica lotes),
  la aplicación inicia el caso o avanza la tarea correspondiente en Bonita a través de su API REST.
- Es **servidor para Bonita**: expone un servicio interno para que, al vencer el plazo, Bonita le pida el
  listado de ofertas. Ese servicio solo responde si Bonita presenta un token compartido.

**Base de datos local (PostgreSQL 16).** Es exclusiva de la aplicación web. Guarda usuarios, municipios,
geografía, emergencias, lotes, ofertas con todas sus versiones y las invitaciones a consorcios. Por la directiva del enunciado, las ofertas
y sus borradores existen solo acá: ni Bonita ni el Sistema Nacional los almacenan.

**Bonita BPM.** Es el orquestador. Conoce el orden de las etapas, quién debe hacer cada tarea y cuánto
dura la convocatoria. No guarda datos de negocio, solo lo necesario para llevar el caso (el número de
emergencia, la duración, el token y el resultado de la validación). Es el único componente que habla
con el Sistema Nacional, y lo hace con conectores REST en las tareas de servicio: pide un token JWT,
envía las ofertas a validar, compromete los recursos adjudicados y los libera al cierre. También es
quien toma la iniciativa de pedir las ofertas a la aplicación web cuando vence el temporizador.

**API del Sistema Nacional (Django REST + JWT, en Docker sobre Render).** Representa al organismo
nacional. Recibe pedidos solo de clientes autenticados con JWT, y las operaciones que cambian el stock
solo las puede hacer un cliente de sistema (Bonita). Valida las ofertas por nivel de competencia,
compromete recursos con bloqueo concurrente y los libera al final. También permite que las ONGs se
registren y ofrece consultas de catálogo (ONGs habilitadas, certificaciones y disponibilidad). Está
documentada con Swagger.

**Base de datos nacional (PostgreSQL 16).** Es exclusiva del Sistema Nacional. Guarda el registro de
ONGs, sus certificaciones, su stock y los compromisos por emergencia. El bloqueo de filas de PostgreSQL
es lo que garantiza que dos emergencias no puedan reservar el mismo recurso a la vez.

<img src="img/erd-nacional.png" alt="Diagrama entidad-relación de la base nacional" width="40%">

*Diagrama entidad-relación de la base `nacional`*

**Comunicación entre componentes.** Todas las flechas del diagrama son llamadas HTTP con mensajes JSON:

| Canal | Quién inicia | Para qué | Cómo se autentica |
|---|---|---|---|
| Usuarios a la aplicación web | El usuario | Usar el sistema | Usuario y contraseña (validados contra Bonita) |
| Aplicación web a Bonita | La aplicación | Iniciar casos y avanzar tareas humanas | Sesión de Bonita del propio usuario |
| Bonita a la aplicación web | Bonita | Obtener las ofertas al cerrar la convocatoria | Token interno compartido |
| Bonita al Sistema Nacional | Bonita | Validar, comprometer y liberar recursos | JWT de cliente de sistema |

La aplicación web y el Sistema Nacional **no se comunican entre sí**: todo pasa por Bonita. Así el
proceso queda en un solo lugar, y cada sistema se puede cambiar o volver a desplegar sin tocar a los
otros mientras se respeten los contratos de los mensajes.

---

## 5.1 Proceso BPM final - Recorrido del flujo

1. **Registro.** El proceso empieza cuando el Operador Municipal registra la emergencia. La aplicación
   web inicia el caso y le pasa a Bonita el número de emergencia y la duración de la convocatoria.
2. **Desglose y publicación.** El Coordinador revisa la información y la divide en lotes. Una tarea de
   servicio publica la convocatoria a toda la red.
3. **Convocatoria con temporizador.** Las ONGs cargan sus ofertas. La tarea tiene un temporizador de
   frontera cuya duración es la que eligió el operador. Cuando vence, la tarea se interrumpe y el
   proceso sigue solo, aunque alguna ONG no haya terminado.
4. **Recolección y validación.** Una tarea de servicio pide a la aplicación web el listado consolidado
   de ofertas. Luego, la tarea "Validación Externa" obtiene un token del Sistema Nacional y le envía las
   ofertas para que las evalúe.
5. **Evaluación de cobertura.** Una compuerta exclusiva revisa si los lotes quedaron cubiertos. Si es
   así, el proceso pasa al Operador. Si no, pasa al Coordinador, que decide entre revisar la información
   (vuelve al desglose de lotes y se abre una nueva convocatoria) o continuar con cobertura parcial.
6. **Adjudicación y compromiso.** El Operador elige las ofertas validadas que mejor cubren sus
   necesidades. Una tarea de servicio pide un token nuevo y registra el compromiso en el Sistema
   Nacional, que reserva los recursos con bloqueo de filas. La compuerta "Evaluar compromiso de los
   recursos" revisa el código de respuesta: con 200 o 201 el proceso sigue a la ejecución; si no
   (por ejemplo, 409 porque otra emergencia ya tomó ese stock), vuelve al Operador para que adjudique
   de nuevo viendo qué faltó.
7. **Ejecución y cierre.** El Coordinador monitorea el despliegue. Las ONGs reciben la notificación y,
   al terminar, marcan sus actividades como finalizadas. Una última tarea de servicio libera los recursos
   en el Sistema Nacional y el proceso termina.

### 5.2 Parámetros, variables, contratos y conectores

**Parámetros**

| Parámetro | Uso |
|---|---|
| `urlAppLocal` | URL base de la aplicación web (`http://localhost:8000`). |
| `tokenInterno` | Token compartido que la app exige en el header `X-Internal-Token`. Igual a `BONITA_API_TOKEN` de la app. |
| `urlNacional` | `https://tp-dssd-rescuesync.onrender.com` |
| `nacionalClientId` / `nacionalClientSecret` | Credenciales del cliente de sistema `bonita` para pedir el JWT. |

**Variables del proceso**

| Variable | Tipo | Contenido |
|---|---|---|
| `emergencia_id` | Entero | Id de la emergencia en la app. Se inicializa con el contrato de instanciación. |
| `duracion_minutos` | Entero | Duración de la convocatoria. Define el temporizador. |
| `json_ofertas_consolidadas` | Texto | Ofertas que devuelve la app al vencer el temporizador. |
| `nationalAccessToken` | Texto | JWT del Sistema Nacional. Se renueva antes de cada llamada porque vence a los 60 minutos. |
| `json_validacion` | Texto | Respuesta de la validación nacional, que se reenvía a la app. |
| `lotes_cubiertos` | Booleano | `all_lots_covered` de la validación. Decide la compuerta de cobertura. |
| `opcionElegida` | Texto | Decisión del coordinador (`inputDecision`). |
| `payLoadOfertas` | Texto | JSON de las ofertas adjudicadas que se comprometen. |
| `json_compromiso` | Texto | Respuesta del compromiso nacional (incluye los faltantes ante un 409). |
| `codigo_compromiso` | Entero | Código HTTP del compromiso. Decide la compuerta de compromiso. |

**Contratos**

| Dónde | Entrada | Efecto |
|---|---|---|
| Instanciación del proceso | `emergencia_id_input`, `duracion_minutos_input` (enteros) | Inicializan `emergencia_id` y `duracion_minutos`. |
| Decidir Curso de Accion | `inputDecision` = `reabrir`, `reformular` o `coberturaParcial` | Se guarda en `opcionElegida`. |
| Seleccionar y Adjudicar Ofertas | `ofertasAdjudicadasInput` (texto JSON) | Se guarda en `payLoadOfertas`. |

**Temporizador.** "Temporizador Carga de Ofertas" es un evento de borde interrumpible sobre
"Cargar Ofertas de Ayuda". Su duración en milisegundos es `duracion_minutos * 60 * 1000`
(60 minutos si no viene el dato). Al vencer, el flujo sigue a "Solicitar Listado Consolidado de Ofertas".

**Conectores REST**

| Tarea | Conector | Momento | Llamada | Cuerpo | Salida |
|---|---|---|---|---|---|
| Solicitar Listado Consolidado de Ofertas | `listadoOfertas` | Entrada | `GET urlAppLocal/api/emergencies/{emergencia_id}/offers/` con `X-Internal-Token` | - | `json_ofertas_consolidadas` |
| Validacion Externa | `1_obtenerToken` | Entrada | `POST urlNacional/api/auth/token/` (formulario) | `grant_type=client_credentials` + credenciales | `nationalAccessToken` |
| Validacion Externa | `2_enviarValidacion` | Entrada | `POST urlNacional/api/validations/` con `Bearer` | `json_ofertas_consolidadas` | `json_validacion`, `lotes_cubiertos` |
| Validacion Externa | `3_informarValidacion` | Salida | `POST urlAppLocal/api/emergencies/{emergencia_id}/validation/` con `X-Internal-Token` | `json_validacion` | - |
| Registrar Compromiso Nacional | `0_obtenerToken` | Entrada | `POST urlNacional/api/auth/token/` | igual que `1_obtenerToken` | `nationalAccessToken` |
| Registrar Compromiso Nacional | `registrarCompromiso` | Entrada | `POST urlNacional/api/emergencies/{emergencia_id}/commitments/` con `Bearer` | `payLoadOfertas` | `json_compromiso`, `codigo_compromiso` |
| Registrar Compromiso Nacional | `informarCompromiso` | Salida | `POST urlAppLocal/api/emergencies/{emergencia_id}/commitment/` con `X-Internal-Token` | `{status_code, body}` armado con `codigo_compromiso` y `json_compromiso` | - |
| Liberar Recursos | `0_obtenerToken` | Entrada | `POST urlNacional/api/auth/token/` | igual que `1_obtenerToken` | `nationalAccessToken` |
| Liberar Recursos | `liberarRecursos` | Entrada | `POST urlNacional/api/emergencies/{emergencia_id}/release/` con `Bearer` | `{}` (libera toda la emergencia) | - |

**Compuertas exclusivas**

| Compuerta | Salida | Condición |
|---|---|---|
| Evaluar Cobertura de Lotes | Se cubren lotes -> Seleccionar y Adjudicar Ofertas | `lotes_cubiertos == true` |
| Evaluar Cobertura de Lotes | No se cubren Lotes -> Decidir Curso de Accion | Flujo por defecto |
| Decision que toma el coordinador. | Continuar con cobertura parcial -> Seleccionar y Adjudicar Ofertas | `opcionElegida == "coberturaParcial"` |
| Decision que toma el coordinador. | Revisar Informacion -> Revisar informacion y desglosar en Lotes | Flujo por defecto (`reabrir` y `reformular`) |
| Evaluar compromiso de los recursos | Se comprometieron los recursos -> Monitorear tareas | `codigo_compromiso == 200 \|\| codigo_compromiso == 201` |
| Evaluar compromiso de los recursos | No se comprometieron los recursos -> Seleccionar y Adjudicar Ofertas | Flujo por defecto |

Los flujos por defecto evitan que un valor nulo deje el caso trabado: si la validación o el
compromiso fallan, el caso vuelve a una persona en lugar de quedar detenido.

---

## 6. Web services desarrollados

La solución expone dos grupos de servicios web. El principal es la **API del Sistema Nacional**,
desplegada en la PaaS Render como contenedor Docker y documentada con Swagger (`https://tp-dssd-rescuesync.onrender.com/api/docs/`).
El segundo son tres **servicios internos de la aplicación web** que Bonita consume al cerrar la convocatoria, al terminar la validación y al registrar el compromiso.
Todos intercambian JSON, salvo el pedido de token, que usa el formato de formulario de OAuth2.

### 6.1 API del Sistema Nacional (Render)

| Servicio | Método y ruta | Entradas | Salidas | Funcionalidad |
|---|---|---|---|---|
| Obtener token de sistema | `POST /api/auth/token/` | `grant_type=client_credentials`, `client_id`, `client_secret` | `access_token` (JWT), `token_type`, `expires_in` (3600 s) | Autentica a Bonita como cliente de sistema y emite el JWT que exigen los demás servicios. |
| Login de administrador | `POST /api/auth/login/` | `username`, `password` | `access` (JWT) | Autentica a los administradores nacionales. Solo acepta superusuarios. |
| Registrar ONG | `POST /api/ongs/register/` | CUIT, nombre, email, certificaciones (recurso, nivel, vencimiento) y recursos (tipo, cantidad) | Datos de la ONG con `is_enabled: false` | Alta de una ONG en el registro nacional. Queda pendiente hasta que un administrador la habilita. |
| Listar ONGs | `GET /api/ongs/` | Filtro opcional `enabled` | Lista de ONGs (CUIT, nombre, email, habilitada) | Consulta las ONGs habilitadas. Un cliente de sistema también ve las pendientes. |
| Detalle de ONG | `GET /api/ongs/{cuit}/` | CUIT en la ruta | ONG con sus certificaciones (con vigencia) y su stock (total, comprometido, disponible) | Consulta la situación completa de una ONG. |
| Consultar certificaciones | `GET /api/certifications/` | Filtros opcionales: ONG, tipo de recurso, vigencia | Certificaciones con nivel y vigencia | Catálogo de competencias certificadas. |
| Disponibilidad global | `GET /api/resources/availability/` | Filtro opcional por tipo de recurso | Por tipo de recurso: total, comprometido y disponible | Capacidad de la red a nivel país. |
| Validar ofertas | `POST /api/validations/` | Emergencia (id y gravedad), sus lotes (recurso y cantidad) y sus ofertas (lote, ONG, ONGs asociadas que aceptaron (`partner_tax_ids`), cantidad) | Por oferta: asignación (`primary`, `support`, `not_enabled`), nivel de competencia, riesgos permitidos, cantidad habilitada y motivos. Por lote: si quedó cubierto. En total: `all_lots_covered` | Evalúa cada oferta por nivel de competencia, sin rechazos binarios. En un consorcio toma la mejor certificación y suma el stock de las ONGs asociadas. No modifica datos. Su resultado decide la compuerta de cobertura en Bonita. |
| Comprometer recursos | `POST /api/emergencies/{id}/commitments/` | Id de emergencia y ofertas adjudicadas (con sus ONGs asociadas) | `201` con los compromisos creados, `200` si ya existían, `409` con los faltantes de stock | Reserva el stock de las ofertas adjudicadas en una transacción con bloqueo de filas en PostgreSQL. En un consorcio reparte la cantidad empezando por la ONG que cargó la oferta y sigue con sus asociadas. Es todo o nada e idempotente. |
| Liberar recursos | `POST /api/emergencies/{id}/release/` | Id de emergencia y, opcional, CUIT de una ONG | Cantidad de compromisos y de unidades liberadas | Libera los recursos al finalizar una ONG o al cerrar el proyecto. Es idempotente. |

Los servicios de catálogo requieren un JWT válido. Validar, comprometer y liberar requieren además que
el token sea de un cliente de sistema. Los servicios públicos (token, login y registro) tienen límite
de pedidos por minuto u hora.

### 6.2 Servicios internos de la aplicación web

| Servicio | Método y ruta | Entradas | Salidas | Funcionalidad |
|---|---|---|---|---|
| Listado consolidado de ofertas | `GET /api/emergencies/{id}/offers/` | Id de emergencia, header `X-Internal-Token`, filtro opcional por estado de oferta | Emergencia (id, estado, gravedad), sus lotes y sus ofertas (lote, recurso, ONG y CUIT, CUIT de las ONGs asociadas que aceptaron (`partner_tax_ids`), cantidad, versión, estado) | Lo llama Bonita cuando vence el temporizador. Devuelve las ofertas vigentes y cierra la convocatoria: las invitaciones a consorcios sin responder vencen. Su respuesta es el cuerpo que Bonita envía a la validación. Al adjudicar, la aplicación le pasa a Bonita el mismo formato con solo las ofertas adjudicadas, que es lo que se compromete. |
| Resultado de la validación | `POST /api/emergencies/{id}/validation/` | Respuesta de la validación nacional, header `X-Internal-Token` | Estado de la emergencia y cantidad de ofertas actualizadas | Lo llama Bonita al terminar la validación externa. Marca cada oferta como validada (principal o de apoyo) o rechazada y deja la emergencia esperando la decisión del coordinador o la adjudicación, según `all_lots_covered`. Es idempotente. |
| Resultado del compromiso | `POST /api/emergencies/{id}/commitment/` | `status_code` y `body` de la respuesta del Sistema Nacional, header `X-Internal-Token` | Id y estado de la emergencia | Lo llama Bonita al terminar "Registrar Compromiso Nacional". Con 200 o 201 la emergencia sigue adjudicada. Con otro código vuelve a esperar la adjudicación: las ofertas habilitadas se pueden elegir de nuevo, se guardan los faltantes de stock y se avisa a las ONGs que su adjudicación quedó sin efecto. Solo aplica a emergencias adjudicadas. |

---

## 7. Métricas para la toma de decisiones

Elegimos cinco métricas. Cada una responde una pregunta concreta de quien conduce la red, y juntas
cubren las tres dimensiones que importan en una emergencia: si la ayuda alcanza, si llega a tiempo y si
la red es sostenible. Combinan datos propios de la aplicación con datos de la API de Bonita: la 7.2 y la
7.5 cruzan las emergencias de la base local con las etapas que Bonita registra de cada caso, y se
calculan con una sola consulta a Bonita.

| Métrica | Cálculo | Fuente | Decisiones que habilita y alerta | Visualización |
|---|---|---|---|---|
| **7.1 Tasa de cobertura al cierre de la convocatoria.** ¿Las ofertas alcanzan para cubrir lo que se pide? ¿Qué recursos faltan sistemáticamente? (Auditor, Coordinador) | Unidades habilitadas por el Sistema Nacional / unidades requeridas en los lotes, al cerrar la convocatoria, por tipo de recurso y por gravedad. | Aplicación web: lotes, ofertas y resultado de la validación nacional. | Recurso siempre por debajo del 100 %: convocar o certificar nuevas ONGs o firmar convenios. Cobertura baja en general: revisar si la ventana es corta. Alerta: menos del 80 % en un recurso durante el último mes. | Barras por tipo de recurso, con la línea del 100 %. |
| **7.2 Tiempo promedio por etapa del proceso.** ¿Cuánto tarda la red en responder y en qué etapa se pierde más tiempo? (Auditor, Coordinador) | Promedio entre inicio y fin de cada etapa (publicación de lotes, convocatoria, validación, decisión, adjudicación, ejecución) y tiempo de registro a adjudicación. | API de Bonita: fechas de las tareas de cada caso. | Cuellos de botella: sumar personal al Centro Coordinador, capacitar a los municipios, ajustar la ventana según la gravedad. Alerta: más de 24 h de registro a adjudicación en una emergencia crítica. | Barras apiladas por etapa, filtrables por gravedad. |
| **7.3 Tasa de resolución en red (consorcios).** ¿Las ONGs colaboran o cada emergencia depende de una sola? (Auditor) | Emergencias adjudicadas con 2 o más ONGs (dueñas de las ofertas y asociadas que aceptaron) / emergencias adjudicadas, y participación de cada ONG en las unidades adjudicadas. | Aplicación web (ofertas por emergencia). | Si una ONG concentra la ayuda, la red es frágil: promover la participación, repartir convocatorias y contactar a las ONGs que participan poco. Alerta: una ONG con más del 50 % de las unidades del mes. | Indicador de porcentaje y torta por ONG. |
| **7.4 Nivel de uso de los recursos de la red.** ¿Cuánta capacidad queda para una nueva emergencia? (Coordinador, Auditor) | Unidades adjudicadas en emergencias abiertas / inventario de las ONGs activas, por tipo de recurso, y recursos movilizados en el mes. | Aplicación web (inventario y ofertas adjudicadas) y API de Bonita (casos activos y su etapa). | Recurso saturado: pedir recursos a otras regiones, priorizar por gravedad o acelerar cierres. Alerta: más del 75 % de un recurso comprometido. | Barras de ocupación con semáforo. |
| **7.5 Tasa de reprocesos del proceso.** ¿Cuántas emergencias llegan a adjudicar por el camino directo y dónde se traba el proceso? (Coordinador, Auditor) | Sobre las emergencias que llegaron a "Seleccionar y Adjudicar Ofertas": % camino directo, % con decisión del Coordinador y % readjudicadas por falta de stock (pueden superponerse), en total y por gravedad. | API de Bonita (tareas archivadas de cada caso) cruzada con la aplicación web (gravedad). | Muchas decisiones: lotes mal dimensionados, ventana corta o faltan ONGs. Muchas readjudicaciones: emergencias compiten por el stock, priorizar o certificar más ONGs. Alerta: más del 30 % de las críticas del mes con reproceso. | Indicador de camino directo y barras agrupadas por gravedad. |
