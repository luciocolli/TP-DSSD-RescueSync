***Grooming final modelo de proceso Etapa 2***

***Todas las tareas de esta etapa fueron desarrolladas por todos los integrantes del grupo.***

* **Tarea 1**: Configuración y Arquitectura Base.  
  * **Descripción**: Inicialización del proyecto backend con Python.  
  * **Duración estimada**: 5 horas.

* **Tarea 2**: Desarrollo del Formulario Web de Emergencias.  
  * **Descripción**: Maquetación e implementación de la vista para que el Operador Municipal registre el nivel de gravedad, la zona afectada y la descripción inicial del desastre.  
  * **Duración estimada:** 4 horas.

* **Tarea 3**: Implementación de la Interfaz de Publicación de Lotes.  
  * **Descripción**: Desarrollo de la pantalla dirigida al Centro Coordinador Regional, permitiendo visualizar la alerta entrante y desglosarla formalmente en "Lotes de Necesidades" específicos.  
  * **Duración estimada:** 3 horas.

* **Tarea 4**: Desarrollo del Formulario de Carga de Ofertas para ONGs.  
  * **Descripción**: Creación de la vista básica que permitirá a las organizaciones registrar sus recursos y personal para cubrir los lotes, interactuando de forma exclusiva con la aplicación web local.  
  * **Duración estimada**: 4 horas.

* **Tarea 5**: Lógica de Persistencia y Endpoints Locales.  
  * **Descripción**: Desarrollo de controladores y configuración para procesar y guardar los datos de los tres formularios en la base de datos local (PostgreSQL).  
  * **Duración estimada**: 6 horas.

* **Tarea 6**: Integración Inicial con la API de Bonita BPM.  
  * **Descripción:** Desarrollo de un servicio cliente que se autentique contra Bonita mediante peticiones HTTP, iniciando una nueva instancia del proceso de forma automática al crearse una emergencia y seteando las variables iniciales necesarias.  
  * **Duración estimada**: 6 horas.

* **Tarea 7**: Validación de Estimaciones y Planificación de Entrega 3\.  
  * **Descripción:** Revisión de las horas insumidas reales frente a este grooming y elaboración de la planificación para la siguiente etapa, la cual estará orientada a la API externa dockerizada con autenticación JWT.  
  * **Duración estimada:** 1 horas

***Grooming modelo de proceso Etapa 3***

***Tareas de la planificación para la Etapa 3***

**Tarea 1**: Diseño y Modelado de la API Externa del Sistema Nacional.

* **Descripción**: Definición formal de la arquitectura de la API externa (endpoints, contratos de datos en JSON, códigos de estado HTTP y estructura del modelo relacional/persistencia para recursos, competencias de ONGs y reservas).  
  * **Duración estimada**: 4 horas.  
  * **Encargado:** Panelo Tomas

  **Tarea 2**: Mecanismo de Seguridad y Autenticación con JWT.

  * **Descripción**: Implementación del flujo de autenticación basado en JSON Web Tokens (JWT). Configuración de endpoints de login, generación de tokens con tiempo de expiración y creación de middlewares/filtros para proteger las rutas privadas del Sistema Nacional.  
  * **Duración estimada**: 5 horas.  
  * **Encargado:** Dias Lourenco Manuel

  **Tarea 3**: Implementación de Endpoints Críticos (Validación y Bloqueo Concurrente de Recursos).

  * **Descripción**: Desarrollo de los servicios REST encargados de validar las competencias de las ONGs intervinientes e implementar el algoritmo de bloqueo transaccional/concurrente para evitar la asignación duplicada o simultánea de recursos en múltiples emergencias.  
  * **Duración estimada**: 6 horas.  
  * **Encargado:** Colli Lucio y García Aragon Alejo

  **Tarea 4**: Contenerización con Docker y Docker Compose.

  * **Descripción**: Creación de los Dockerfiles optimizados para el servicio y armado del **`docker-compose.yml`** que orqueste la base de datos externa y la API del Sistema Nacional, configurando variables de entorno, redes y persistencia de volúmenes.  
  * **Duración estimada**: 4 horas.  
  * **Encargado:** Santa Cruz Joaquín

  **Tarea 5**: Integración de Conectores REST en Bonita BPM.

  * **Descripción**: Configuración e implementación de los conectores HTTP de Bonita para interactuar con la API externa en los puntos del flujo correspondientes (*Validación Externa*, *Registrar Compromiso Nacional* y *Liberar Recursos*), inyectando el Bearer Token JWT en los headers de las peticiones.  
  * **Duración estimada**: 6 horas.  
  * **Encargado:** Colli Lucio y Dias Lourenco Manuel

**Tarea 6**: Pruebas de Integración y Casos de Prueba.

* **Descripción**: Realización de pruebas integrales comunicando el backend local, el motor de Bonita y la API externa. Verificación de los flujos principales y alternativos, controlando el correcto bloqueo de recursos, la validación del token JWT y el manejo de respuestas en caso de error.

  * **Duración estimada**: 4 horas.  
  * **Encargado:** García Aragon Alejo y Panelo Tomas


