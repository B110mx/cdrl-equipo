# Análisis de operaciones CRUD y su relación conceptual con HTTP

## Portada

**Institución:** [Nombre de la institución]  
**Asignatura:** Bases de datos en la nube  
**Proyecto:** Cloud Data Reliability Lab (CDRL)  
**Alumno(a):** [Nombre completo]  
**Docente:** [Nombre del docente]  
**Grupo:** [Grupo]  
**Fecha:** [Fecha de entrega]

> Completa tus datos personales y redacta con tus palabras la conclusión individual antes de entregar.

## 1. Introducción

CRUD es el acrónimo de crear (*Create*), consultar (*Read*), actualizar (*Update*) y eliminar (*Delete*) información. En este proyecto, esas operaciones se realizan directamente contra DynamoDB o PostgreSQL usando el SDK de AWS y SQL. Una API REST podría exponer operaciones similares mediante métodos HTTP como `POST`, `GET`, `PUT`, `PATCH` y `DELETE`.

**El repositorio no implementa endpoints HTTP ni devuelve códigos de respuesta HTTP.** En este documento, las correspondencias HTTP son propuestas conceptuales. Los resultados reales del programa son diccionarios, listas, valores booleanos, `None` o excepciones de Python.

## 2. Almacenes y métodos de acceso a datos

| Almacén | Métodos encontrados | Uso en este repositorio |
|---|---|---|
| DynamoDB, mediante `boto3` | `transact_write_items`, `query`, `put_item`, `get_item` | Crear y eliminar con transacciones; consultar eventos e índices; guardar documentos actualizados; leer auditoría. |
| PostgreSQL, mediante DB-API | `cursor.execute(sql, parámetros)`, `commit()`, `rollback()` | Ejecutar `INSERT` y `SELECT` parametrizados; confirmar o revertir la transacción. |
| MongoDB | `insertOne()`, `findOne()`, `find()`, `replaceOne()`, `updateOne()`, `deleteOne()` | No se utilizan en el código analizado. |

Las operaciones equivalentes de DynamoDB no se llaman `insertOne()` o `updateOne()`: el repositorio usa las operaciones propias del SDK de AWS. PostgreSQL se consulta con sentencias SQL.

## 3. Operaciones identificadas en el código

Las ubicaciones son archivos y líneas de la raíz del repositorio. La columna “Resultado implementado” describe lo que devuelve la función en Python cuando tiene éxito; no representa una respuesta HTTP.

| Operación | Función y ubicación | Método de acceso a datos | Resultado implementado |
|---|---|---|---|
| Crear evento en DynamoDB | `DocumentEventStore.create_event`, [src/document_store.py](../src/document_store.py#L279) | `transact_write_items` con dos acciones `Put`: reserva el `event_id` e inserta el evento de forma atómica. | Devuelve el evento guardado como diccionario. |
| Crear idempotentemente | `DocumentEventStore.put_event_idempotent`, [src/document_store.py](../src/document_store.py#L306) | Consulta primero con `get_event`; crea si no existe. No duplica una repetición idéntica. | Devuelve `{"created": True/False, "event": ...}`. |
| Consultar un evento | `DocumentEventStore.get_event`, [src/document_store.py](../src/document_store.py#L347) | `query` contra `EventIdIndex`. | Devuelve un diccionario si existe o `None` si no existe. |
| Consultar por dispositivo y periodo | `DocumentEventStore.events_by_device`, [src/document_store.py](../src/document_store.py#L361) | `query` usando la clave compuesta de la tabla. | Devuelve una lista, posiblemente vacía. |
| Consultar eventos paginados | `DocumentEventStore.paginate_events_by_device`, [src/document_store.py](../src/document_store.py#L436) | `query` con tamaño de página y cursor. | Devuelve `{"items": [...], "next_cursor": ...}`; sin resultados, `items` es `[]` y el cursor `None`. |
| Consultar por métrica y unidad | `DocumentEventStore.events_by_metric_unit`, [src/document_store.py](../src/document_store.py#L476) | `query` contra `MetricUnitTimeIndex`. | Devuelve una lista, posiblemente vacía. |
| Actualizar campos mutables | `DocumentEventStore.update_event`, [src/document_store.py](../src/document_store.py#L494) | Obtiene el evento, combina y valida cambios, y ejecuta `put_item` condicionado a que exista. | Devuelve el documento actualizado. |
| Reemplazar documento | `DocumentEventStore.replace_event_document`, [src/document_store.py](../src/document_store.py#L515) | Obtiene y valida el evento y luego guarda el reemplazo mediante `put_item` condicionado a existencia. | Devuelve el documento reemplazado. |
| Eliminar evento | `DocumentEventStore.delete_event`, [src/document_store.py](../src/document_store.py#L544) | Obtiene el evento y ejecuta `transact_write_items` con dos acciones `Delete`. | Devuelve `True` si lo eliminó o `False` si no existía. |
| Insertar medición en PostgreSQL | `TelemetryManager.insert_measurement`, [src/telemetry.py](../src/telemetry.py#L128) | `cursor.execute()` con `INSERT INTO` y parámetros; luego `commit()`. | No devuelve un valor explícito (`None`). El éxito se refleja en la confirmación y en que no se lance una excepción. |
| Consultar mediciones | `measurements_by_device`, [src/relational.py](../src/relational.py#L39) | `SELECT` parametrizado por dispositivo y periodo. | Lista de diccionarios; vacía si no hay coincidencias. |
| Consultar resumen de métricas | `metric_summary`, [src/relational.py](../src/relational.py#L58) | `SELECT` agregado por métrica y unidad. | Lista de diccionarios; vacía si no hay coincidencias. |
| Consultar dispositivos por estado | `devices_by_status`, [src/relational.py](../src/relational.py#L73) | `SELECT` con `LEFT JOIN` y conteo de mediciones. | Lista de diccionarios; incluye dispositivos sin mediciones. |

**Alcance del CRUD relacional:** la capa de aplicación para PostgreSQL tiene funciones de inserción y consulta, pero no se identificaron funciones de actualización o eliminación de mediciones. Las sentencias `UPDATE` o `DELETE` presentes en pruebas y scripts sirven para preparar o limpiar datos de prueba; no son endpoints ni operaciones de aplicación para usuarios. `seed_database` carga datos iniciales y no es una operación CRUD de usuario.

## 4. Validaciones, errores y datos inexistentes

### DynamoDB

- Antes de crear o actualizar un evento, el código valida el documento. Un documento que no cumple el contrato genera `InvalidEventError`.
- Si `create_event` encuentra un identificador duplicado, genera `DuplicateEventError`. En `put_event_idempotent`, repetir el mismo contenido se acepta sin duplicar; reutilizar el identificador con contenido distinto genera `DuplicateEventError`.
- `get_event` devuelve `None` cuando no encuentra el identificador. Una consulta por colección sin coincidencias devuelve una lista vacía.
- `update_event` y `replace_event_document` generan `EventNotFoundError` si el evento no existe. Cambiar campos inmutables o reemplazar con otra identidad genera `InvalidEventError`.
- `delete_event` devuelve `False` si el evento no existía y `True` si se eliminó junto con su reserva.
- `get_event` genera `DataIntegrityError` si el índice devuelve más de un documento para un ID que debe ser único.
- Los errores de AWS que no se manejan específicamente se propagan como excepciones del SDK. Esta capa no los convierte a HTTP.

### PostgreSQL y control de acceso

- `TelemetryManager.validate_telemetry_data` rechaza UUID, dispositivo, fecha, métrica, valor, unidad o metadatos inválidos con `TelemetryValidationError` ([src/telemetry.py](../src/telemetry.py#L66)).
- Si falla el `INSERT`, `insert_measurement` ejecuta `rollback()` y propaga un `RuntimeError`. Las validaciones de las consultas relacionales producen `ValueError` ante periodos, identificadores, límites o estados inválidos.
- Una consulta válida sin coincidencias devuelve una lista vacía. Un fallo de base de datos no se convierte en una respuesta HTTP en estas funciones.
- `AuthorizedDocumentStore` autoriza antes de delegar y registra auditoría. Si el rol no tiene permiso, produce `AccessDeniedError`; tampoco es una respuesta HTTP ([src/access_control.py](../src/access_control.py#L115)).

## 5. Relación conceptual con métodos y códigos HTTP

**Toda esta tabla es hipotética:** describe cómo una API REST futura podría traducir los resultados y errores reales. El proyecto no implementa esas rutas ni respuestas.

| Operación o escenario | Método HTTP posible | Código HTTP posible | Relación con el comportamiento real y justificación |
|---|---|---|---|
| Consultar un evento existente | `GET /events/{id}` | `200 OK` | `get_event` devuelve un documento; la API podría incluirlo en el cuerpo. |
| Consultar un evento individual inexistente | `GET /events/{id}` | `404 Not Found` | `get_event` devuelve `None`; la API podría traducir esa ausencia a recurso no encontrado. |
| Consultar colección o página sin coincidencias | `GET /events` | `200 OK` | Las funciones devuelven lista vacía; la consulta tuvo éxito y no encontrar filas no es un error. |
| Crear un evento nuevo | `POST /events` | `201 Created` | `create_event` devuelve el documento creado; la API podría indicar la ubicación del recurso. |
| Crear con identificador ya usado por otro documento | `POST /events` | `409 Conflict` | `DuplicateEventError` representa un conflicto con el recurso existente. |
| Repetir creación idempotente del mismo documento | `PUT /events/{id}` o `POST /events` idempotente | `200 OK` al repetir; `201 Created` al crearlo inicialmente | `put_event_idempotent` devuelve el evento existente sin duplicarlo. El contrato de la API debe definir la estrategia. |
| Crear o actualizar con datos inválidos | `POST`, `PUT` o `PATCH` | `400 Bad Request` o `422 Unprocessable Content` | La validación lanza excepciones de dominio; una API tendría que elegir y documentar cómo mapearlas. |
| Actualizar campos mutables de un evento existente | `PATCH /events/{id}` | `200 OK` | `update_event` devuelve el documento actualizado. |
| Reemplazar un evento existente | `PUT /events/{id}` | `200 OK` | `replace_event_document` devuelve el documento reemplazado. |
| Actualizar o reemplazar un evento inexistente | `PATCH` o `PUT /events/{id}` | `404 Not Found` | La implementación genera `EventNotFoundError`; no hay recurso objetivo. |
| Eliminar un evento existente | `DELETE /events/{id}` | `204 No Content` | `delete_event` devuelve `True`; una API podría confirmar la eliminación sin cuerpo. |
| Eliminar un evento inexistente | `DELETE /events/{id}` | `404 Not Found` o `204 No Content` | La función devuelve `False`. `404` comunica ausencia; `204` también es una opción si el contrato trata DELETE como idempotente. |
| Intentar cambiar un campo inmutable | `PATCH` o `PUT /events/{id}` | `400 Bad Request` o `422 Unprocessable Content` | El cambio viola las reglas del recurso y genera `InvalidEventError`. |
| Usuario reconocido sin permiso para la operación | Método protegido | `403 Forbidden` | `AccessDeniedError` representa denegación de autorización. El repositorio no implementa autenticación HTTP. |
| Fallo inesperado del servidor o base de datos | Cualquier método | `500 Internal Server Error` | Sería una posible traducción de una excepción no recuperada. La API debería registrar detalles sin exponerlos al cliente. |

El código `401 Unauthorized` solo correspondería si una futura API implementa autenticación y no recibe credenciales válidas. No es un comportamiento actual del repositorio. Los códigos de esta sección son propuestas, no resultados medidos ni devueltos por las pruebas.

## 6. Pruebas que respaldan el análisis

Estas pruebas verifican valores, excepciones y operaciones Python/BD; no verifican códigos HTTP.

| Prueba y ubicación | Qué demuestra |
|---|---|
| `test_normal_crud_operations`, [tests/test_document_store.py](../tests/test_document_store.py#L33) | Crea, consulta, actualiza y elimina un evento; después comprueba que la lectura ya no lo encuentra. |
| `test_limits_duplicate_insertion`, [tests/test_document_store.py](../tests/test_document_store.py#L56) | La creación duplicada genera `DuplicateEventError`. |
| `test_limits_absence_handling`, [tests/test_document_store.py](../tests/test_document_store.py#L68) | La lectura ausente devuelve `None`, la actualización ausente genera `EventNotFoundError` y la eliminación ausente devuelve `False`. |
| `test_declared_failure_invalid_schema_rejected`, [tests/test_document_store.py](../tests/test_document_store.py#L84) | Un evento inválido se rechaza con `InvalidEventError`. |
| `test_normal_queries` y `test_empty_queries`, [tests/test_relational.py](../tests/test_relational.py#L72) | Comprueban resultados de consultas PostgreSQL y listas vacías cuando no hay coincidencias. |
| `test_limits_invalid_parameters`, [tests/test_relational.py](../tests/test_relational.py#L110) | Comprueba que parámetros inválidos producen `ValueError`. |
| `test_insert_measurement_success` y `test_insert_measurement_db_error_rolls_back`, [tests/test_telemetry.py](../tests/test_telemetry.py#L187) | Comprueban el `INSERT` parametrizado, `commit()` en éxito y `rollback()` si falla. |
| `test_limite_lector_no_escribe_y_no_invoca_el_almacen`, [tests/test_security_access.py](../tests/test_security_access.py#L73) | Comprueba que la denegación de permisos se audita y no llega al almacén. |

Comandos útiles para ejecutar las pruebas desde PowerShell:

```powershell
# Pruebas unitarias de inserción con base de datos simulada
.\.venv\Scripts\python.exe -m unittest tests.test_telemetry -v

# Pruebas de PostgreSQL; requiere el servicio PostgreSQL configurado y disponible
.\.venv\Scripts\python.exe -m unittest tests.test_relational -v

# Pruebas de DynamoDB; requiere DynamoDB Local configurado y disponible
.\.venv\Scripts\python.exe -m unittest tests.test_document_store -v
```

Captura el resultado del comando que efectivamente ejecutes. No presentes una prueba escrita en el archivo como si ya la hubieras ejecutado. Las pruebas que dependen de PostgreSQL o DynamoDB requieren que el servicio correspondiente esté disponible.

## 7. Capturas de pantalla y pies de figura

**Las capturas todavía deben agregarse.** Esta sección especifica capturas del código y de las pruebas reales; no se deben sustituir por imágenes de código ajeno ni por los extractos de texto de este informe. Toma las capturas en tu propio VS Code/terminal, sin editar el contenido de la evidencia, y pégalas bajo su pie de figura.

### Figura 1. Creación de evento en DynamoDB

Captura `create_event` y la llamada `transact_write_items` en [src/document_store.py](../src/document_store.py#L279). Debe verse el nombre de la función y el código que escribe el evento.

**Captura:** [Pegar imagen aquí]

### Figura 2. Consulta de evento

Captura `get_event` y la llamada `query` contra `EventIdIndex` en [src/document_store.py](../src/document_store.py#L347). Debe poder leerse cómo maneja el resultado vacío.

**Captura:** [Pegar imagen aquí]

### Figura 3. Actualización y eliminación

Captura `update_event` con `put_item` y `delete_event` con `transact_write_items` en [src/document_store.py](../src/document_store.py#L494). Si no caben legiblemente en una imagen, usa dos capturas.

**Capturas:** [Pegar imagen(es) aquí]

### Figura 4. Acceso relacional

Captura el `INSERT` parametrizado de [src/telemetry.py](../src/telemetry.py#L128) y las consultas `SELECT` de [src/relational.py](../src/relational.py#L39). Usa imágenes separadas si el texto queda pequeño.

**Capturas:** [Pegar imagen(es) aquí]

### Figura 5. Prueba CRUD exitosa

Captura `test_normal_crud_operations` de [tests/test_document_store.py](../tests/test_document_store.py#L33) y, por separado o en la misma imagen, la salida real del comando de prueba con resultado exitoso.

**Capturas:** [Pegar imagen(es) aquí]

### Figura 6. Errores y registros inexistentes

Captura `test_limits_duplicate_insertion`, `test_limits_absence_handling` y `test_declared_failure_invalid_schema_rejected` de [tests/test_document_store.py](../tests/test_document_store.py#L56), junto con la salida real de su ejecución.

**Capturas:** [Pegar imagen(es) aquí]

### Figura 7. Pruebas PostgreSQL y rollback

Captura `test_empty_queries` y `test_limits_invalid_parameters` en [tests/test_relational.py](../tests/test_relational.py#L85), además de `test_insert_measurement_db_error_rolls_back` en [tests/test_telemetry.py](../tests/test_telemetry.py#L216) y su resultado de ejecución.

**Capturas:** [Pegar imagen(es) aquí]

### Figura 8. Tabla HTTP conceptual

Captura la tabla de la sección 5. Incluye la nota que explica que los métodos y códigos HTTP son propuestas y no respuestas reales del proyecto.

**Captura:** [Pegar imagen aquí]

## 8. Conclusión individual

En este repositorio, el programa accede directamente a DynamoDB y PostgreSQL: invoca operaciones del SDK o ejecuta SQL, y recibe valores o excepciones. No hay un intermediario que reciba una solicitud HTTP ni traduzca esos resultados a códigos HTTP. Una API REST agregaría esa capa y tendría que definir sus rutas, validaciones y respuestas. Por eso, un `None`, una lista vacía o `EventNotFoundError` son resultados internos del programa, no códigos HTTP por sí mismos.

> **Personaliza este apartado con tu reflexión individual:** explica con tus palabras qué cambia al acceder directamente a una base de datos frente a hacerlo mediante una API REST.
