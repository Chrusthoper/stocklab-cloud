# StockLab — Gestor de Inventario Cloud

Aplicación web completa de gestión de inventario: API REST en **FastAPI**, persistencia en
**MongoDB** mediante **Motor** (cliente asíncrono), validación con **Pydantic v2**, una tarea
computacional intensiva ejecutada con **`asyncio.to_thread()`** y un frontend en **HTML5 + CSS3 +
JavaScript Vanilla** servido por la propia aplicación con `StaticFiles`.

El objetivo didáctico central es demostrar que el servidor **sigue atendiendo peticiones HTTP
mientras un cálculo CPU-bound está en ejecución**, sin bloquear el event loop.

---

## 1. Descripción

StockLab permite:

- Registrar, consultar, editar y eliminar productos (nombre, SKU único, descripción, existencias,
  umbral mínimo, demanda diaria y precio unitario).
- Ver un panel con productos registrados, productos con existencias bajas, unidades totales y
  valor del inventario.
- Buscar por nombre o SKU, filtrar por stock bajo y paginar resultados.
- Lanzar un cálculo intensivo de CPU y observar su resultado, sus iteraciones y su tiempo real de
  ejecución.

Todo lo que muestra la interfaz proviene de la API real (`fetch()`); no hay datos ficticios.

---

## 2. Tecnologías utilizadas

| Componente | Tecnología | Versión verificada |
|---|---|---|
| Lenguaje | Python | 3.14.3 |
| Framework web | FastAPI | 0.135.1 |
| Servidor ASGI | Uvicorn | 0.38.0 |
| Validación | Pydantic v2 | 2.12.5 |
| Configuración | pydantic-settings | 2.13.1 |
| Driver MongoDB | Motor (`AsyncIOMotorClient`) | 3.7.1 |
| Driver base | PyMongo | 4.20.2 |
| Base de datos | MongoDB (Atlas o local) | probado con 8.2.5 |
| HTTP cliente (demo/tests) | httpx | 0.28.1 |
| Pruebas | pytest + pytest-asyncio + mongomock-motor | 8.4.2 / 1.3.0 / 0.0.36 |
| Frontend | HTML5, CSS3, JavaScript Vanilla | — |

> **Motor está deprecado desde el 14/05/2025** (MongoDB recomienda la API async de PyMongo para
> proyectos nuevos). Se mantiene aquí porque es un requisito explícito de la práctica; el código
> está aislado en `app/db/mongodb.py`, de modo que migrar a `pymongo.AsyncMongoClient` solo afecta
> a ese módulo. Calendario oficial: fin de vida el 14/05/2026 y solo correcciones críticas hasta el
> 14/05/2027.

### Compatibilidad de Motor con Python 3.14 (auditoría)

| Comprobación | Resultado |
|---|---|
| Última versión publicada en PyPI | **3.7.1** (14/05/2025); `requires_python >=3.9`, classifiers hasta 3.13 |
| ¿Existe Motor 3.8.0 instalable? | **No.** Ni en PyPI ni en las etiquetas/releases de GitHub; la rama `master` se identifica como `3.7.2.dev0` y su changelog titula «Motor 3.8.0» un apartado aún sin publicar |
| Motor 3.7.1 sobre Python 3.14.3 | Funciona: suite completa (73 unitarias + 3 de integración), CRUD asíncrono real y **cero `DeprecationWarning`** con `-W error::DeprecationWarning` |
| Motor `master` (3.7.2.dev0, el futuro 3.8.0) sobre 3.14.3 | También pasa la suite, pero instala desde Git (sin versión publicada ni hash de release): no es reproducible y añade código no liberado |

Decisión: **se mantiene `motor==3.7.1`**. La actualización a 3.8.0 no es posible todavía sin
depender de un snapshot de Git; cuando se publique, el cambio se limita a `requirements.txt` y una
línea de versión en el README, porque la API `AsyncIOMotorClient` utilizada no cambia. Si en el
futuro se migra a PyMongo async, `MongoManager` es el único punto a tocar.

---

## 3. Arquitectura general

```
Navegador  ──fetch()──►  FastAPI (uvicorn)
                             │
                             ├─ /api/products/**   → CRUD (Motor, async)
                             ├─ /api/analytics/**  → asyncio.to_thread(cpu_intensive_task)
                             ├─ /api/health        → ligero, sin BD
                             ├─ /api/health/db     → ping real a MongoDB
                             └─ /static/** + /     → HTML/CSS/JS

FastAPI ── lifespan ──► MongoManager (1 cliente por proceso)
                             │ ping de verificación
                             │ creación de índices (sku único)
                             └─ cierre ordenado al apagar
```

Decisiones relevantes:

- **Una sola conexión** a MongoDB creada en `lifespan` y guardada en `app.state.mongo`. No hay
  cliente global creado al importar módulos ni conexiones por petición.
- **Sin operaciones síncronas** de MongoDB dentro de los endpoints: todo pasa por Motor.
- **Errores semánticos**: 201/200/204 en éxito, 400 id malformado, 404 inexistente, 409 SKU
  duplicado, 422 validación, 503 base de datos no disponible, 500 controlado sin trazas.
- **Degradación elegante**: si MongoDB no responde al arrancar, la API arranca igualmente
  (`MONGODB_REQUIRED_AT_STARTUP=false`), `/api/health` y la tarea intensiva siguen funcionando y el
  CRUD devuelve 503 con un mensaje de diagnóstico sin credenciales.

### Estructura del repositorio

```
stocklab-cloud/
├── app/
│   ├── main.py                  # create_app(), lifespan, StaticFiles, manejadores de error
│   ├── core/config.py           # Settings (pydantic-settings), URI enmascarada
│   ├── db/mongodb.py            # MongoManager: connect/ping/índices/close
│   ├── models/product.py        # documento tal y como vive en MongoDB (ObjectId, datetime)
│   ├── schemas/product.py       # ProductCreate/Update/Out/ListResponse/InventorySummary
│   ├── schemas/analytics.py     # CpuTaskResponse
│   ├── routers/products.py      # CRUD + /summary
│   ├── routers/analytics.py     # POST /api/analytics/cpu-task
│   ├── routers/health.py        # /api/health y /api/health/db
│   ├── services/cpu_service.py  # cálculo CPU-bound síncrono + verificación
│   └── static/                  # index.html, css/styles.css, js/app.js, favicon.svg
├── scripts/demo_concurrency.py  # demostración HTTP de concurrencia
├── tests/                       # conftest + products + analytics + validation + integración
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## 4. Requisitos previos

- Python **3.11+** (verificado en 3.14.3).
- Acceso a **MongoDB Atlas** (o una instancia local de MongoDB ≥ 6).
- `git` (opcional, para clonar).

---

## 5. Instalación

```bash
git clone <url-del-repo> stocklab-cloud
cd stocklab-cloud

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install --upgrade pip
pip install -r requirements.txt
```

---

## 6. Configuración de MongoDB Atlas

1. Crea una cuenta/clúster gratuito en <https://www.mongodb.com/cloud/atlas>.
2. **Database Access** → *Add New Database User* con usuario y contraseña (rol
   `readWrite` sobre la base de datos `stocklab`).
3. **Network Access** → *Add IP Address*. Para desarrollo puedes permitir tu IP actual; para
   producción usa rangos concretos (nunca `0.0.0.0/0` de forma permanente).
4. **Clusters → Connect → Drivers → Python**: copia la cadena `mongodb+srv://...`.
5. La base de datos no hay que crearla a mano: MongoDB la crea al insertar el primer producto. La
   colección `products` y su **índice único sobre `sku`** los crea la aplicación en el arranque.

### Alternativa sin Atlas (desarrollo local)

```bash
mkdir -p data/db
mongod --dbpath ./data/db --port 27017 --bind_ip 127.0.0.1
# y en .env:  MONGODB_URI=mongodb://127.0.0.1:27017/
```

---

## 7. Configuración del archivo `.env`

```bash
cp .env.example .env
```

```env
MONGODB_URI=mongodb+srv://<usuario>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority
MONGODB_DATABASE=stocklab
APP_HOST=127.0.0.1
APP_PORT=8000

# opcionales
MONGODB_TIMEOUT_MS=5000
MONGODB_REQUIRED_AT_STARTUP=false
PRODUCTS_DEFAULT_PAGE_SIZE=20
PRODUCTS_MAX_PAGE_SIZE=100
CPU_TASK_DEFAULT_SECONDS=4
CPU_TASK_MAX_SECONDS=8
```

`.env` está en `.gitignore`; **nunca** se versiona. La URI se enmascara (`://***:***@`) en logs y
mensajes de error.

---

## 8. Ejecución

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

- Interfaz: <http://127.0.0.1:8000/>
- Documentación interactiva: <http://127.0.0.1:8000/docs>
- OpenAPI JSON: <http://127.0.0.1:8000/openapi.json>

También: `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` o
`python -m app.main` (usa `APP_HOST`/`APP_PORT` del `.env`).

---

## 9. Endpoints

| Método | Endpoint | Descripción | Códigos |
|---|---|---|---|
| GET | `/api/products` | Lista paginada (`page`, `page_size`, `q`, `low_stock_only`) | 200, 422, 503 |
| POST | `/api/products` | Crea producto | 201, 409, 422 |
| GET | `/api/products/{id}` | Consulta producto | 200, 400, 404 |
| PUT | `/api/products/{id}` | Actualiza campos enviados | 200, 400, 404, 409, 422 |
| DELETE | `/api/products/{id}` | Elimina producto | 204, 400, 404 |
| GET | `/api/products/summary` | Agregación: productos, unidades, valor, stock bajo | 200 |
| POST | `/api/analytics/cpu-task` | Cálculo intensivo (`duration_seconds`) | 200, 422 |
| GET | `/api/health` | Salud del servidor (sin BD) | 200 |
| GET | `/api/health/db` | Ping a MongoDB con latencia | 200, 503 |

### Ejemplos

```bash
# Crear
curl -X POST http://127.0.0.1:8000/api/products \
  -H 'Content-Type: application/json' \
  -d '{
        "name": "Teclado mecánico 75%",
        "sku": "kb-001",
        "description": "Switches lineales",
        "quantity": 25,
        "min_stock": 5,
        "daily_demand": 1.5,
        "unit_price": 89.9
      }'
# → 201  (sku normalizado a "KB-001")

# Listar / buscar / filtrar
curl "http://127.0.0.1:8000/api/products?page=1&page_size=10&q=teclado&low_stock_only=false"

# Resumen del inventario
curl http://127.0.0.1:8000/api/products/summary

# Actualizar (solo los campos enviados)
curl -X PUT http://127.0.0.1:8000/api/products/<ID> \
  -H 'Content-Type: application/json' -d '{"quantity": 3}'

# Eliminar
curl -X DELETE http://127.0.0.1:8000/api/products/<ID>     # → 204

# Cálculo intensivo (por defecto 4 s, máximo configurable)
curl -X POST "http://127.0.0.1:8000/api/analytics/cpu-task?duration_seconds=4"

# Salud
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/health/db
```

Respuesta del cálculo intensivo:

```json
{
  "status": "completed",
  "duration_requested_seconds": 4.0,
  "elapsed_seconds": 4.001,
  "request_seconds": 4.005,
  "iterations": 1336000,
  "primes_found": 102559,
  "checksum": 815530825,
  "executed_in": "asyncio.to_thread",
  "thread_name": "asyncio_0"
}
```

---

## 10. Pruebas automatizadas

```bash
pytest -v
```

- 73 pruebas unitarias/de API con un cliente **Motor en memoria** (`mongomock-motor`): no requieren
  credenciales ni red.
- 3 pruebas de integración contra MongoDB real, **saltadas** si no defines la URI:

```bash
STOCKLAB_TEST_MONGODB_URI="mongodb+srv://user:pass@cluster.mongodb.net/" pytest -m integration -v
```

Cobertura de las pruebas:

| Área | Qué se comprueba |
|---|---|
| Validación | campos obligatorios, negativos, límites de longitud, SKU normalizado/inválido, campos extra, actualización vacía, 422 sin trazas |
| CRUD | alta 201, consulta, actualización, borrado 204, 404, 400 id malformado, 409 SKU duplicado, paginación, búsqueda, filtro de stock bajo, resumen |
| Procesamiento | resultado verificable (`verify_result`), consumo real de CPU, `asyncio.to_thread` invocado, hilo secundario, límites de duración, event loop libre durante el cálculo |
| Integración | persistencia real, índice único en el servidor, `/api/health/db` |

---

## 11. Demostración de concurrencia

Con el servidor en marcha, en otra terminal:

```bash
python scripts/demo_concurrency.py --duration 4 --interval 0.4
```

El script:

1. Comprueba `/api/health`.
2. Lanza `POST /api/analytics/cpu-task?duration_seconds=4`.
3. Mientras esa petición sigue pendiente, sondea `/api/health` cada 400 ms y mide latencias.
4. Espera el resultado del cálculo y contrasta ambos tiempos.
5. Sale con código 0 solo si al menos una petición de salud terminó **antes** de que el cálculo
   acabara.

Evidencia real de una ejecución (MongoDB local, Python 3.14.3):

```
[21:09:45.446] → POST http://127.0.0.1:8000/api/analytics/cpu-task?duration_seconds=4.0
[21:09:45.870]    GET /api/health → 200 en   23.1 ms   | cálculo sigue en curso
[21:09:46.283]    GET /api/health → 200 en   12.4 ms   | cálculo sigue en curso
[21:09:46.691]    GET /api/health → 200 en    7.0 ms   | cálculo sigue en curso
...
[21:09:49.208]    GET /api/health → 200 en   22.7 ms   | cálculo sigue en curso
[21:09:49.609] ✓ Cálculo finalizado: 1,336,000 iteraciones, 102,559 primos, checksum 815530825
   Hilo de ejecución: asyncio_0 (asyncio.to_thread)

Peticiones /api/health durante el cálculo: 9
   atendidas con 200 mientras el cálculo seguía pendiente: 9
   latencia mínima / mediana / máxima: 7.0 / 19.2 / 23.1 ms
```

---

## 12. Cómo se usa `asyncio.to_thread()` (y por qué importa el GIL)

`app/services/cpu_service.py` contiene una función **síncrona** que trabaja de verdad: recorre
enteros, calcula primalidad por divisiones sucesivas y acumula un checksum modular, hasta agotar el
tiempo pedido. No hay `time.sleep()`.

El endpoint es `async` y hace exactamente esto:

```python
result = await asyncio.to_thread(cpu_intensive_task, requested)
```

Consecuencias:

1. `asyncio.to_thread` ejecuta la función en el **pool de hilos por defecto** del event loop: el
   hilo que atiende la petición queda libre y puede seguir procesando otras conexiones.
2. Por eso `/api/health` responde en milisegundos mientras el cálculo lleva segundos en marcha
   (evidencia del apartado 11).
3. **El GIL sigue existiendo.** Para código Python puro no hay paralelismo real de CPU entre hilos:
   el cálculo ocupa un núcleo y el bucle principal alterna entre hilos. Lo que se demuestra —y es
   lo que pide la práctica— es **capacidad de respuesta**, no speed-up. Con varias peticiones
   simultáneas el trabajo se reparte entre hilos (y podría incluso ralentizarse por contención del
   GIL); el paralelismo real requeriría `ProcessPoolExecutor` o extensiones que liberen el GIL.
4. `verify_result(n)` recalcula el estado final para `n` iteraciones: permite comprobar que el
   checksum y el número de primos son reproducibles (`tests/test_analytics.py`).

---

## 13. Resultados verificados en este entorno

| Comprobación | Resultado |
|---|---|
| `pytest -v` (unitarias) | **73 passed, 3 skipped** (integración sin URI) |
| `pytest -m integration` contra MongoDB 8.2.5 | **3 passed** |
| CRUD real por HTTP | 201 / 200 / 200 / 204 / 404 / 400 / 409 / 422 comprobados |
| `/api/health` | 200, sin tocar la BD |
| `/api/health/db` | 200, latencia ≈ 0.6–0.8 ms (local) |
| Demo de concurrencia | 9 sondeos de salud durante un cálculo de 4 s, latencias 7–23 ms |
| Frontend | alta, edición, búsqueda, borrado con confirmación y tarea CPU verificados en navegador |
| Motor 3.7.1 / Python 3.14.3 | suite completa y CRUD asíncrono sin avisos de deprecación |
| Instalación limpia desde el tarball | venv nuevo + `pip install -r requirements.txt` + `pytest` verificado (ver informe de auditoría) |

> **Pendiente de verificación con Atlas real:** este entorno no dispone de credenciales de Atlas.
> Todas las pruebas de integración se ejecutaron contra una instancia **MongoDB 8.2.5 local**
> (`mongodb://127.0.0.1:27017`), que usa el mismo protocolo y driver. Para cerrar esa verificación:
> rellenar `MONGODB_URI` en `.env`, arrancar la app y ejecutar
> `STOCKLAB_TEST_MONGODB_URI=... pytest -m integration -v` y `curl /api/health/db`.
>
> **Requisitos externos que debe aportar quien despliegue:** (1) Python ≥ 3.11; (2) una instancia de
> MongoDB accesible — Atlas con usuario, contraseña y su IP en *Network Access*, o un `mongod`
> local; (3) el archivo `.env` con `MONGODB_URI` (no se distribuye); (4) puerto libre para Uvicorn
> (8000 por defecto). Nada más: no hay servicios del autor, rutas personales ni configuración oculta.

---

## 14. Problemas encontrados y soluciones

| Problema | Solución |
|---|---|
| `mongomock` lanza `KeyError` al evaluar `count_documents({"$expr": ...})` sobre una colección vacía | La API corta antes: si `total == 0` devuelve página vacía sin ejecutar el `$expr` (también ahorra una consulta en producción) |
| Fechas sin zona horaria al leer documentos (mocks o datos antiguos) | `ProductOut._as_utc()` normaliza a UTC-aware antes de serializar |
| Respuesta de POST y GET diferían en microsegundos | Se trunca `created_at`/`updated_at` a milisegundos antes de insertar (precisión real de BSON) |
| `thread_name` reportaba el hilo del event loop | El nombre del hilo se captura **dentro** de `cpu_intensive_task`, es decir, en el hilo que realmente calcula |
| Límite de duración fijo en la firma del endpoint | Se valida contra `request.app.state.settings`, de modo que `CPU_TASK_MAX_SECONDS` es configurable y testeable |
| El frontend necesita el valor total del inventario, no solo de la página | Endpoint `GET /api/products/summary` con agregación `$group` |

---

## 15. Limitaciones conocidas

- Sin autenticación ni autorización (fuera del alcance de la práctica).
- Sin TLS: para exponer la app usa un proxy inverso (Caddy/Nginx) o `--ssl-keyfile`.
- La paginación usa `skip/limit`; con colecciones muy grandes convendría paginación por cursor.
- `total_value` e `inventory_value` se calculan con `float`; para contabilidad estricta habría que
  usar `Decimal` o `bson.Decimal128`.
- El cálculo intensivo está limitado por `CPU_TASK_MAX_SECONDS` (8 s por defecto); no hay cola ni
  cuota por usuario.
- **Motor está deprecado y sin versión 3.8.0 publicada**: fin de vida el 14/05/2026 (correcciones
  críticas hasta 2027). La migración a `pymongo.AsyncMongoClient` afecta solo a `app/db/mongodb.py`.
- La integración con **MongoDB Atlas** no se ha podido verificar con credenciales reales; sí con
  MongoDB 8.2.5 local (mismo driver y protocolo). Ver el apartado 13.
- `starlette` 1.10 emite un aviso al usar `TestClient` con `httpx` (sugiere `httpx2`). Es solo un
  aviso de la suite de pruebas; no afecta a la aplicación.
