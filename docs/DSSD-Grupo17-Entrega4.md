***Diagrama de Gantt***

* **Enlace al diagrama:** [Diagrama de Gantt - ENTREGA 4 GRUPO 17](https://docs.google.com/spreadsheets/d/1aQ1HAlopai4SRj6nt0KNJ6SG_xO0RSumGruarC4Oxb8/edit?usp=sharing)

***Descripción y Aclaraciones del Diagrama de Gantt***  
A continuación se detalla la descripción del diagrama de Gantt y las justificaciones de los desvíos respecto a los groomings entregados en las etapas anteriores:

* **Modalidad de Trabajo y Asignación de Tareas:** En la planificación inicial (como en el grooming para la Etapa 2), las tareas se habían repartido y asignado de forma individual a distintos integrantes del grupo. Sin embargo, en el diagrama de Gantt definitivo se indica que "Todos" los integrantes participaron en todas las tareas. Esto se debe a que, sobre la marcha, nos dimos cuenta de que éramos mucho más efectivos trabajando en conjunto mediante llamadas de Discord; esta dinámica nos permitió destrabar problemas más rápido y garantizó que todos aprendiéramos a la par sobre cada componente de la arquitectura.

* **Incorporación de Tareas Omitidas:** Al confeccionar el diagrama final, agregamos algunas tareas retrospectivamente que no habíamos declarado en los groomings de las primeras entregas. Decidimos incluirlas ahora para que el cronograma refleje de manera fiel, realista y completa todo el esfuerzo y el trabajo que efectivamente nos llevó desarrollar las etapas previas.

* **Replanificación de las Tareas de la Entrega 4:** En el grooming presentado en la Entrega 3, habíamos estimado desarrollar la Interfaz de Adjudicación, la Aplicación de Indicadores (Dashboard) y el Flujo de Notificaciones durante esta Etapa 4\. No obstante, luego de realizar una consulta a la cátedra, nos aclararon que esas funcionalidades corresponden estrictamente a la terminación del sistema y debían encararse en la etapa final. Por este motivo, las desestimamos de la ejecución de la Entrega 4 y las reubicamos en el Gantt bajo la "Entrega 5".

* **Estado de las Tareas de la Entrega 5:** Es importante aclarar que las tareas correspondientes a la Entrega 5 solo cuentan con su respectiva estimación en horas. Al tratarse de actividades que aún no se han ejecutado, no registran horas reales insumidas ni marcas ("X") de progreso efectivo en las columnas de las semanas. 

* **Criterio de Cálculo de los Totales y Diferencias:** Los valores totales que figuran al pie del diagrama de Gantt se calculan mediante la sumatoria de los valores correspondientes a cada columna. En el caso de la **Total Horas Estimación**, se suman todas las estimaciones de horas registradas en las distintas filas. De igual manera, la columna de **Total Horas Reales** surge de la sumatoria de todas las horas efectivamente insumidas en las tareas realizadas. Por último, la columna de **Total Horas Diferencia** se obtiene sumando las diferencias individuales entre las horas estimadas y las horas reales de cada tarea. Cabe aclarar que la Entrega 1 no presenta una diferencia, debido a que no se realizó una estimación previa de sus tareas. Asimismo, la Entrega 5 tampoco registra una diferencia, ya que sus actividades aún no fueron ejecutadas y, por lo tanto, todavía no se dispone de las horas reales insumidas para realizar dicha comparación.


***Grooming final modelo de proceso Etapa 4***

***Todas las tareas de esta etapa fueron desarrolladas por todos los integrantes del grupo.***  
**Tarea 1**: Análisis de Tiempos de Ejecución y Cálculo de Desvíos. 

* **Descripción**: Recopilación de todas las tareas ejecutadas en las etapas anteriores Bonita BPM, base de datos local y API Cloud). Comparación exhaustiva de los tiempos inicialmente estimados contra el tiempo real de desarrollo para documentar los desvíos del proyecto   
  * **Duración estimada**: 2 horas.

* **Tarea 2**: Planificación de Actividades Restantes para la Entrega Final   
  * **Descripción**: Desglose y estimación de las tareas pendientes necesarias para culminar el sistema, abarcando la vista de adjudicación, el desarrollo del dashboard directivo y la redacción del informe final.   
  * **Duración estimada:** 2 horas.

* **Tarea 3**: Elaboración del Diagrama de Gantt.   
  * **Descripción**: Desarrollo de la pantalla dirigida al Centro Coordinador Regional, permitiendo visualizar la alerta entrante y desglosarla formalmente en "Lotes de Necesidades" específicos.  
  * **Duración estimada:** 3 horas.

* **Tarea 4**: Validación de Estimaciones y Planificación de Entrega 5  
  * **Descripción**: Revisión y validación de las estimaciones de horas de las tareas pendientes, junto con la planificación y organización de las actividades correspondientes a la Entrega 5\.   
  * **Duración estimada**: 1 horas.

***Tareas de la planificación para la Etapa 5*** 

***Todas las tareas de esta etapa serán desarrolladas por todos los integrantes del grupo.*** 

* **Tarea 1:** Resolución de Observaciones Técnicas  
  * **Descripción:** Implementación de los arreglos, refactorizaciones y ajustes generales sobre los componentes del sistema desarrollados previamente, tomando como base el feedback y los lineamientos específicos indicados luego de la consulta.  
  * **Duración estimada:** 3 horas**.**

* **Tarea 2:** Desarrollo de Interfaz de Adjudicación Municipal   
  * **Descripción:** Construcción de la vista en el frontend donde el municipio afectado visualizará únicamente las ofertas que ya fueron validadas externamente por el Sistema Nacional, permitiendo seleccionar y adjudicar de forma definitiva aquellas propuestas que mejor cubran las necesidades de la emergencia.  
  * **Duración estimada:** 5 horas.

* **Tarea 3:** Desarrollo de la Aplicación de Indicadores / Dashboard   
  * **Descripción:** Implementación del panel de métricas y reportes para el personal directivo. Permite obtener información combinando datos propios de la base de datos local (suministros movilizados, estado de consorcios) con los tiempos promedio de resolución extraídos de la API de Bonita, incorporando visualizaciones y opciones de exportación.  
  * **Duración estimada:** 6 horas.

* **Tarea 4:** Notificaciones Formales y Flujo de Cierre Bilateral  
  * **Descripción:** Implementación de la lógica para que el sistema notifique formalmente a las ONGs tras la adjudicación, junto con la interfaz en la aplicación local para que marquen sus actividades como finalizadas una vez concluida su labor en el terreno, disparando el cierre operativo.  
  * **Duración estimada:** 4 horas.

* **Tarea 5:** Pruebas de Integración End-to-End (E2E) del Sistema Distribuido  
  * **Descripción:** Ejecución de pruebas integrales sobre el flujo completo de punta a punta (desde el registro de emergencia en la app local, pasando por el temporizador y validación en la API cloud de Bonita, hasta la adjudicación, compromiso concurrente y liberación final).  
  * **Duración estimada:** 4 horas.

* **Tarea 6:** Redacción del Informe Final y Preparación de Coloquio  
  * **Descripción:** Elaboración y estructuración del informe final del trabajo práctico ajustado al modelo propuesto por la cátedra, documentando cada componente, su rol y su interacción en la arquitectura distribuida final, además de la preparación de la defensa para el coloquio.  
  * **Duración estimada:** 8 horas.

