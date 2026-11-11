# DSSD 2026 - Grupo 17 - Entrega 5

**RescueSync: Informe final del trabajo integrador**

Semana del 19/11/2026

## Integrantes

| Apellido y nombre 
|---|
| Colli Lucio 
| Dias Lourenco Manuel 
| García Aragon Alejo 
| Panelo Tomas 
| Santa Cruz Joaquín 




## 1. Resumen

RescueSync coordina la respuesta ante desastres naturales a nivel regional. Conecta a los municipios
afectados con un Centro Coordinador Regional, con las ONGs y organismos de rescate, y con un Sistema
Nacional que lleva el registro de las competencias y los recursos de cada ONG.

La solución es una arquitectura distribuida de tres sistemas independientes que se comunican por HTTP:

| Sistema | Rol en la arquitectura | Tecnología |
|---|---|---|
| **Bonita BPM** | Orquestador: modela el ciclo de vida de la emergencia, administra la ventana de ofertas con un temporizador y llama a los demás sistemas. | Bonita Open Solution (proyecto Maven `app/`) |
| **Aplicación web local** | Interfaz de los cuatro perfiles y dueña de los datos operativos: emergencias, lotes, ofertas y sus versiones. | Django 5.1, DRF, HTMX, Tailwind, PostgreSQL 16 (`app_local/`) |
| **API del Sistema Nacional** | Servicio externo en el cloud: valida competencias, compromete recursos con bloqueo concurrente y los libera al cierre. | Django 5.1, DRF, JWT, Swagger, PostgreSQL 16, Docker (`app_sistema_nacional/`) |


El principio que ordena toda la arquitectura es la separación de responsabilidades que pide el
enunciado: **Bonita es dueño del flujo y del tiempo**, **la aplicación local es dueña de las ofertas**
y **el Sistema Nacional es dueño de los recursos comprometidos**. Ningún sistema lee la base de datos
de otro: toda la información viaja en mensajes HTTP con contratos JSON explícitos.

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



## 3. Arquitectura final

### Diagrama de componentes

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



## 4. Interacción entre componentes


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
    alt lotes no cubiertos
        BON->>CO: tarea "Decidir Curso de Accion"
        CO-->>BON: reformular lotes o cobertura parcial
    end
    BON->>OP: tarea "Seleccionar y Adjudicar Ofertas"
    OP-->>BON: ofertas adjudicadas
    BON->>NAC: POST /api/emergencies/id/commitments/ (FOR UPDATE)
    NAC-->>BON: 201 compromisos o 409 faltantes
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
