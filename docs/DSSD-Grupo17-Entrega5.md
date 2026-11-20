# DSSD 2026 - Grupo 17 - Entrega 5

**RescueSync: Informe final del trabajo integrador**

**Grupo N.° 17**

Semana del 19/11/2026

## Integrantes

| Apellido y nombre 
|---|
| Colli Lucio 
| Dias Lourenco Manuel 
| García Aragon Alejo 
| Panelo Tomas 
| Santa Cruz Joaquín 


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
| **Consorcios entre ONGs** | El consorcio se forma con las ONGs que ofertan en la misma emergencia. Cada ONG carga su propia oferta y ve, en solo lectura, lo que ofrecen las demás. | Cada ONG sigue siendo responsable de lo que ofrece, y aun así puede coordinarse con las otras para no repetir recursos. Así lo acordamos en la corrección de la Entrega 2. |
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
* **Formulario de gestión de ofertas y consorcio (`Representante de ONG`):** Permite cargar ofertas parciales o totales por lote, editar ofertas vigentes generando nuevas versiones trazables con autor y fecha mientras la ventana esté abierta, y consultar en modo lectura las ofertas de otras ONGs de la misma emergencia.
* **Formulario de decisión ante cobertura insuficiente (`Centro Coordinador Regional`):** Se habilita cuando al vencer el temporizador la validación indica que no todos los lotes quedaron cubiertos; permite elegir entre reformular los lotes (reabriendo convocatoria) o continuar con cobertura parcial.
* **Formulario de selección y adjudicación de ofertas (`Operador Municipal`):** Presenta las ofertas validadas por el Sistema Nacional (con su clasificación de rol/habilitación y cobertura) para seleccionar las que se adjudican y notificar a las ONGs.
* **Panel de seguimiento, cierre de actividades y dashboard (`Coordinador`, `ONG` y `Auditor / Directivo`):** Permite monitorear el despliegue, registrar la finalización de actividades por ONG para liberar recursos y visualizar el dashboard gerencial (Sección 8).

### 2.4 Arquitectura de la aplicación web y modelo de base de datos local

La aplicación web sigue una arquitectura en capas sobre **Django + HTMX**, separando vistas/controladores (endpoints HTTP y fragmentos HTMX), lógica de negocio/integración (clientes REST hacia Bonita con sesión del usuario y token interno para el callback de ofertas) y persistencia sobre **PostgreSQL 16** (`rescuesync`).

El **modelo de base de datos local** almacena exclusivamente los datos operativos y de negocio de la red regional y el historial de ofertas:

* **Identidad y geografía (accounts, geo)**: User, Municipality, Province y Locality.
* **Emergencias y planificación (emergencies)**: Emergency y Lot (lotes de necesidades cuantificados por emergencia).
+ **Ofertas, versiones y avisos (offers)**: Offer, OfferVersion (historial de versiones de cada oferta) y Notification.
* **Organizaciones e inventario local (organizations)**: ONG, Certification e InventoryItem.
* **Integración con el motor (bonita)**: ProcessInstance (seguimiento de la instancia del proceso asociada).

---

## 3. Casos de uso

### 3.1 Diagrama de casos de uso

```mermaid
flowchart LR
    OP(["Operador Municipal"])
    CO(["Centro Coordinador Regional"])
    ONG(["Representante de ONG"])
    AU(["Auditor / Directivo"])
    BON(["Bonita (temporizador)"])
    NAC(["Sistema Nacional"])

    subgraph RescueSync
        CU01((CU01 Registrar emergencia))
        CU02((CU02 Desglosar en lotes y publicar))
        CU03((CU03 Cargar oferta de ayuda))
        CU04((CU04 Modificar oferta))
        CU05((CU05 Ver ofertas de otras ONGs))
        CU06((CU06 Cerrar convocatoria y validar ofertas))
        CU07((CU07 Decidir curso de acción))
        CU08((CU08 Adjudicar ofertas))
        CU09((CU09 Comprometer recursos))
        CU10((CU10 Monitorear ejecución))
        CU11((CU11 Marcar actividades finalizadas))
        CU12((CU12 Liberar recursos))
        CU13((CU13 Consultar indicadores))
        CU14((CU14 Registrar ONG en el Sistema Nacional))
        CU15((CU15 Gestionar inventario))
    end

    OP --- CU01
    OP --- CU08
    CO --- CU02
    CO --- CU07
    CO --- CU10
    CO --- CU13
    ONG --- CU03
    ONG --- CU04
    ONG --- CU05
    ONG --- CU11
    ONG --- CU14
    ONG --- CU15
    AU --- CU13
    BON --- CU06
    CU06 --- NAC
    CU09 --- NAC
    CU12 --- NAC
    CU08 -. include .-> CU09
    CU11 -. include .-> CU12
    CU03 -. extend .-> CU05
```

### 3.2 Resumen de casos de uso

| ID | Caso de uso | Actor principal | Descripción |
|---|---|---|---|
| CU01 | Registrar emergencia | Operador Municipal | Carga tipo de desastre, gravedad, zona, descripción y duración de la convocatoria. Se inicia el proceso en Bonita. |
| CU02 | Desglosar en lotes y publicar | Centro Coordinador | Divide la emergencia en lotes de necesidades cuantificados y publica la convocatoria. |
| CU03 | Cargar oferta de ayuda | Representante de ONG | Ofrece una cantidad de un recurso para un lote, total o parcial. |
| CU04 | Modificar oferta | Representante de ONG | Actualiza su oferta dentro de la ventana. Cada cambio genera una nueva versión. Mientras la ventana siga abierta también puede retirarla, y el retiro queda como una versión más. |
| CU05 | Ver ofertas de otras ONGs | Representante de ONG | Consulta en solo lectura lo que ofrecen las otras ONGs en la misma emergencia (consorcio). |
| CU06 | Cerrar convocatoria y validar ofertas | Bonita (temporizador) | Al vencer el plazo, Bonita pide las ofertas a la aplicación, que deja de aceptar cambios, y el Sistema Nacional las evalúa por nivel de competencia. Bonita le informa el resultado a la aplicación, que marca cada oferta como validada (principal o de apoyo) o rechazada, con sus motivos. |
| CU07 | Decidir curso de acción | Centro Coordinador | Ante cobertura insuficiente, ve la cobertura de cada lote y elige reformular los lotes o continuar con cobertura parcial. |
| CU08 | Adjudicar ofertas | Operador Municipal | Elige, entre las ofertas validadas, las que mejor cubren sus necesidades. Cada ONG recibe en la aplicación una notificación que indica si su oferta fue seleccionada. Si el Sistema Nacional no puede reservar los recursos, el operador vuelve a adjudicar viendo qué faltó. |
| CU09 | Comprometer recursos | Sistema Nacional | Reserva el stock de las ofertas adjudicadas para que no se use en otra emergencia. |
| CU10 | Monitorear ejecución | Centro Coordinador | Inicia la ejecución y sigue, por ONG, el avance del despliegue y el resultado del compromiso nacional. |
| CU11 | Marcar actividades finalizadas | Representante de ONG | Informa que su ONG terminó su trabajo en la emergencia. Cuando terminan todas las ONGs adjudicadas, la emergencia se cierra y se liberan los recursos. |
| CU12 | Liberar recursos | Sistema Nacional | Devuelve el stock comprometido para que quede disponible en otras emergencias. |
| CU13 | Consultar indicadores | Auditor / Directivo, Coordinador | Revisa el dashboard con las métricas del proceso (sección 8) en gráficos interactivos y exporta los datos en CSV o JSON. |
| CU14 | Registrar ONG en el Sistema Nacional | Representante de ONG | Da de alta su ONG con certificaciones y stock. Queda pendiente hasta que un administrador nacional la habilita. |
| CU15 | Gestionar inventario | Representante de ONG | Da de alta, edita y elimina los recursos disponibles de su ONG. Es la base de la métrica 8.4. |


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
geografía, emergencias, lotes, ofertas y todas sus versiones. Por la directiva del enunciado, las ofertas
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

## 5. Proceso BPM final

El diagrama del proceso, exportado desde Bonita Studio, se entrega aparte. El proceso tiene cuatro carriles, uno por cada actor: Operador Municipal, Centro Coordinador Regional, Representante de ONG y Sistema Nacional.

### 5.1 Recorrido del flujo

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

Los conectores no tienen URLs ni credenciales fijas: usan parámetros del proceso, que se cargan en
**Configurar > Local > Parámetros**. Para pasar de la API nacional local a la de Render solo se
cambia `urlNacional` y se vuelve a desplegar.

**Parámetros**

| Parámetro | Uso |
|---|---|
| `urlAppLocal` | URL base de la aplicación web (`http://localhost:8000`). |
| `tokenInterno` | Token compartido que la app exige en el header `X-Internal-Token`. Igual a `BONITA_API_TOKEN` de la app. |
| `urlNacional` | URL base de la API del Sistema Nacional (Render). |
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
desplegada en la PaaS Render como contenedor Docker y documentada con Swagger (`<BASE_URL>/api/docs/`).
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
| Validar ofertas | `POST /api/validations/` | Emergencia (id y gravedad), sus lotes (recurso y cantidad) y sus ofertas (lote, ONG, cantidad) | Por oferta: asignación (`primary`, `support`, `not_enabled`), nivel de competencia, riesgos permitidos, cantidad habilitada y motivos. Por lote: si quedó cubierto. En total: `all_lots_covered` | Evalúa cada oferta por nivel de competencia, sin rechazos binarios. No modifica datos. Su resultado decide la compuerta de cobertura en Bonita. |
| Comprometer recursos | `POST /api/emergencies/{id}/commitments/` | Id de emergencia y ofertas adjudicadas | `201` con los compromisos creados, `200` si ya existían, `409` con los faltantes de stock | Reserva el stock de las ofertas adjudicadas en una transacción con bloqueo de filas en PostgreSQL. Es todo o nada e idempotente. |
| Liberar recursos | `POST /api/emergencies/{id}/release/` | Id de emergencia y, opcional, CUIT de una ONG | Cantidad de compromisos y de unidades liberadas | Libera los recursos al finalizar una ONG o al cerrar el proyecto. Es idempotente. |

Los servicios de catálogo requieren un JWT válido. Validar, comprometer y liberar requieren además que
el token sea de un cliente de sistema. Los servicios públicos (token, login y registro) tienen límite
de pedidos por minuto u hora.

### 6.2 Servicios internos de la aplicación web

| Servicio | Método y ruta | Entradas | Salidas | Funcionalidad |
|---|---|---|---|---|
| Listado consolidado de ofertas | `GET /api/emergencies/{id}/offers/` | Id de emergencia, header `X-Internal-Token`, filtro opcional por estado de oferta | Emergencia (id, estado, gravedad), sus lotes y sus ofertas (lote, recurso, ONG y CUIT, cantidad, versión, estado) | Lo llama Bonita cuando vence el temporizador. Devuelve las ofertas vigentes y cierra la convocatoria. Su respuesta es el cuerpo que Bonita envía a la validación. Al adjudicar, la aplicación le pasa a Bonita el mismo formato con solo las ofertas adjudicadas, que es lo que se compromete. |
| Resultado de la validación | `POST /api/emergencies/{id}/validation/` | Respuesta de la validación nacional, header `X-Internal-Token` | Estado de la emergencia y cantidad de ofertas actualizadas | Lo llama Bonita al terminar la validación externa. Marca cada oferta como validada (principal o de apoyo) o rechazada y deja la emergencia esperando la decisión del coordinador o la adjudicación, según `all_lots_covered`. Es idempotente. |
| Resultado del compromiso | `POST /api/emergencies/{id}/commitment/` | `status_code` y `body` de la respuesta del Sistema Nacional, header `X-Internal-Token` | Id y estado de la emergencia | Lo llama Bonita al terminar "Registrar Compromiso Nacional". Con 200 o 201 la emergencia sigue adjudicada. Con otro código vuelve a esperar la adjudicación: las ofertas habilitadas se pueden elegir de nuevo, se guardan los faltantes de stock y se avisa a las ONGs que su adjudicación quedó sin efecto. Solo aplica a emergencias adjudicadas. |

---

## 7. Interacción entre componentes


```mermaid
sequenceDiagram
    autonumber
    actor OP as Operador
    actor CO as Coordinador
    actor ONG as Representante ONG
    participant APP as App local
    participant BON as Bonita
    participant NAC as API Nacional

    OP->>APP: POST /emergencies/new/
    APP->>BON: instantiation(emergencia_id_input, duracion_minutos_input)
    APP->>BON: ejecutar "Registrar Emergencia"
    CO->>APP: POST /emergencies/id/lots/new/
    APP->>BON: ejecutar "Revisar informacion y desglosar en Lotes"
    BON->>BON: Publicar convocatoria, arma el timer
    ONG->>APP: POST /offers/new/ y /offers/id/edit/ (versiones)
    Note over BON: vence "Temporizador Carga de Ofertas"
    BON->>APP: GET /api/emergencies/id/offers/ (X-Internal-Token)
    APP-->>BON: JSON consolidado (emergencia pasa a esperando validacion)
    BON->>NAC: POST /api/auth/token/ (client credentials)
    NAC-->>BON: access_token
    BON->>NAC: POST /api/validations/ (Bearer)
    NAC-->>BON: perfiles por oferta, all_lots_covered
    BON->>APP: POST /api/emergencies/id/validation/ (X-Internal-Token)
    alt lotes no cubiertos
        BON->>CO: tarea "Decidir Curso de Accion"
        CO-->>BON: reformular lotes o cobertura parcial
    end
    loop hasta reservar los recursos
        BON->>OP: tarea "Seleccionar y Adjudicar Ofertas"
        OP-->>BON: ofertas adjudicadas (ofertasAdjudicadasInput)
        BON->>NAC: POST /api/auth/token/ y POST /api/emergencies/id/commitments/ (FOR UPDATE)
        NAC-->>BON: 201 compromisos o 409 faltantes
        BON->>APP: POST /api/emergencies/id/commitment/ (X-Internal-Token)
    end
    BON->>CO: tarea "Monitorear tareas"
    BON->>ONG: tarea "Recibe notificacion y marca actividades finalizadas"
    BON->>NAC: POST /api/emergencies/id/release/
    NAC-->>BON: recursos liberados
```

El diagrama muestra cómo colaboran las personas y los tres sistemas a lo largo de una emergencia, desde
que se registra hasta que se cierra. Se puede leer como una historia en cinco momentos.

**1. Se registra la emergencia y se definen las necesidades.** El Operador Municipal carga la
emergencia en la aplicación web. La aplicación guarda los datos y le avisa a Bonita que empezó un
caso nuevo, junto con el tiempo que va a durar la convocatoria. Después, el Coordinador Regional revisa
la situación y la desglosa en lotes de necesidades (por ejemplo, médicos, alimentos o agua). Con eso,
Bonita publica la convocatoria y empieza a correr el reloj.

**2. Las ONGs ofrecen ayuda mientras la convocatoria está abierta.** Los representantes de las ONGs
cargan sus ofertas en la aplicación web y las pueden corregir todas las veces que necesiten, siempre
que la convocatoria siga abierta. Cada cambio queda registrado. También ven lo que ofrecen las otras
ONGs en la misma emergencia, para complementarse en lugar de repetir recursos. Durante esta etapa
Bonita no interviene: solo espera a que se cumpla el plazo.

**3. Se cierra la convocatoria y el Sistema Nacional evalúa las ofertas.** Cuando vence el tiempo,
Bonita toma la iniciativa: le pide a la aplicación web todas las ofertas recibidas y, desde ese
momento, no se aceptan más cambios. Luego se identifica ante el Sistema Nacional y le envía las
ofertas para que las evalúe. El Sistema Nacional no responde con un simple "sí" o "no": indica para
cada ONG si puede actuar como responsable principal o como apoyo, según sus certificaciones y sus
recursos disponibles, y si las necesidades quedan cubiertas en su conjunto.

**4. Se decide y se adjudica.** Si las ofertas no alcanzan, Bonita le devuelve la decisión al
Coordinador Regional, que puede reformular los lotes y volver a abrir la convocatoria o seguir adelante
con lo que hay. Cuando hay ofertas suficientes, o el coordinador decide continuar, el Operador
Municipal elige las que mejor cubren sus necesidades. Bonita registra entonces esa elección en el
Sistema Nacional, que reserva los recursos de esas ONGs para que no puedan comprometerlos en otra
emergencia al mismo tiempo. Si dos emergencias compiten por los mismos recursos, el Sistema Nacional
atiende un pedido por vez y nunca asigna más de lo que existe.

**5. Se ejecuta la ayuda y se cierra la emergencia.** El Coordinador Regional sigue el avance del
despliegue en el terreno. Cuando cada ONG termina su trabajo, lo informa en la aplicación. Al final,
Bonita le avisa al Sistema Nacional que el proyecto terminó, y los recursos de las ONGs vuelven a
quedar disponibles para futuras emergencias.

En resumen, cada sistema cumple un papel claro: **la aplicación web** es donde trabajan las personas y
se guardan las ofertas, **Bonita** marca los tiempos y lleva el proceso de una etapa a la siguiente, y
**el Sistema Nacional** valida a las ONGs y cuida que los recursos no se asignen dos veces.

---

## 8. Métricas para la toma de decisiones

Elegimos cuatro métricas. Cada una responde una pregunta concreta de quien conduce la red, y juntas
cubren las tres dimensiones que importan en una emergencia: **si la ayuda alcanza**, **si llega a
tiempo** y **si la red es sostenible**. Combinan datos propios de la aplicación con datos de la API de
Bonita, como pide el enunciado.

### 8.1 Tasa de cobertura al cierre de la convocatoria

| | |
|---|---|
| Pregunta | ¿Las ofertas de la red alcanzan para cubrir lo que se pide? ¿Qué recursos faltan sistemáticamente? |
| Cálculo | Unidades ofrecidas y habilitadas por el Sistema Nacional / unidades requeridas en los lotes, al cerrar la convocatoria. Se muestra por tipo de recurso y por gravedad de la emergencia. |
| Fuente | Aplicación web: lotes, ofertas y el resultado de la validación nacional que Bonita le informa a la aplicación. |
| Quién la usa | Auditor / Directivo y Centro Coordinador. |
| Decisiones que habilita | Si un recurso queda siempre por debajo del 100 % (por ejemplo, médicos en emergencias críticas), convocar o certificar nuevas ONGs que lo aporten, o firmar convenios con otros organismos. Si la cobertura es baja en general, revisar si la ventana de la convocatoria es demasiado corta. |
| Alerta sugerida | Cobertura menor al 80 % en un tipo de recurso durante el último mes. |
| Visualización | Barras por tipo de recurso, con la línea del 100 %. |

### 8.2 Tiempo promedio por etapa del proceso

| | |
|---|---|
| Pregunta | ¿Cuánto tarda la red en responder y en qué etapa se pierde más tiempo? |
| Cálculo | Promedio del tiempo entre el inicio y el fin de cada etapa (registro a publicación de lotes, convocatoria, validación, decisión del coordinador, adjudicación, ejecución), y tiempo total desde el registro hasta la adjudicación. |
| Fuente | API de Bonita: fechas de inicio y fin de las tareas de cada caso. |
| Quién la usa | Auditor / Directivo y Centro Coordinador. |
| Decisiones que habilita | Detectar cuellos de botella. Por ejemplo, si el desglose en lotes demora horas, sumar personal al Centro Coordinador. Si la adjudicación demora, recordar o capacitar a los municipios. Ajustar la duración por defecto de la convocatoria según la gravedad. |
| Alerta sugerida | Tiempo de registro a adjudicación mayor a 24 horas en una emergencia crítica. |
| Visualización | Barras apiladas por etapa (cuánto aporta cada una al tiempo total), filtrables por gravedad. |

### 8.3 Tasa de resolución en red (consorcios)

| | |
|---|---|
| Pregunta | ¿Las ONGs colaboran entre sí o cada emergencia depende de una sola organización? |
| Cálculo | Emergencias adjudicadas con ofertas de 2 o más ONGs / emergencias adjudicadas. Se complementa con la participación de cada ONG en el total de unidades adjudicadas. |
| Fuente | Aplicación web (ofertas por emergencia). |
| Quién la usa | Auditor / Directivo. |
| Decisiones que habilita | Si la tasa es baja o una sola ONG concentra la mayor parte de la ayuda, la red es frágil: si esa ONG no está disponible, nadie cubre. Promover la participación de más ONGs, o repartir las convocatorias. También muestra qué ONGs participan poco y conviene contactar. |
| Alerta sugerida | Una ONG con más del 50 % de las unidades adjudicadas en el mes. |
| Visualización | Indicador de porcentaje y torta de participación por ONG. |

### 8.4 Nivel de uso de los recursos de la red

| | |
|---|---|
| Pregunta | ¿Cuánta capacidad le queda a la red para responder a una nueva emergencia? |
| Cálculo | Unidades adjudicadas en emergencias abiertas (adjudicadas o en ejecución) / inventario declarado por las ONGs activas, por tipo de recurso. Se complementa con los recursos movilizados en el mes. |
| Fuente | Aplicación web (inventario de las ONGs y ofertas adjudicadas) y API de Bonita (casos activos y etapa en la que está cada uno). |
| Quién la usa | Centro Coordinador y Auditor / Directivo. |
| Decisiones que habilita | Si un recurso supera un nivel alto de uso, la red no puede absorber otra emergencia de ese tipo: pedir recursos a otras regiones, priorizar emergencias por gravedad o acelerar el cierre de las emergencias en ejecución para liberar recursos. |
| Alerta sugerida | Más del 75 % de un tipo de recurso comprometido. |
| Visualización | Barras de ocupación por tipo de recurso, con semáforo verde, amarillo y rojo. |
