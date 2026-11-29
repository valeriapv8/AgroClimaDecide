# Prompt de implementación (backend) v3 — AgroClima

> Nombre provisional. Pega este archivo completo a Antigravity. Lee todo antes de escribir código.
> Esta versión **reemplaza** a las anteriores: el alcance está recortado para **12 horas** y alineado con la rúbrica del hackathon.

---

## 0. Contexto

Hackathon Regional 2026 – Santa Cruz, **Reto 2: Producir con más certeza**. Backend que, a partir de **lotes de soya registrados por productores**, calcula **etapa fenológica, estrés hídrico y una curva de cosecha esperada por semana** para centros de acopio, y avisa a productores por Telegram. La IA (Claude) **solo explica** resultados calculados por un motor de reglas; nunca inventa números.

**Línea del reto:**
> Ayudamos a **centros de acopio y técnicos** a **anticipar cuánta soya y en qué semana llegará** en **San Julián**, usando los lotes que registran los propios productores, y lo comprobamos con **un backtest climático de la campaña 2023-2024**.

## 1. Prioridades según la rúbrica (indicadas por el equipo)

| Criterio | Puntos | Qué significa para el código |
|---|---|---|
| **B. Uso de IA** (desempate) | 25 | IA con **evidencia medible**: test anti-alucinaciones, casos de prueba, métricas |
| **Comparación sin IA vs con IA** | 8 | `?explain=false` = sistema tradicional; `?explain=true` = con IA; **mismos casos de prueba** |
| **Ética** | 10 | Datos mínimos, etiquetas de origen, límites declarados, IA que no inventa (ver §13) |
| **Bonus idioma** | hasta +5 | `?lang=es\|en` en explicador, mapa y etiquetas de visualización |
| **F. Costos operativos post-evento** | 10 | Estimación documentada en el README (ver §16) |
| **Reglas** | — | Commits pequeños (nada de un commit masivo), **Code Freeze 30 min antes del pitch**, declaración transparente de uso de IA |

Todo lo que no sirva a una de estas filas o al motor central se recorta.

## 2. Recorte de alcance (decidido, no se negocia)

**Dentro:**
- Motor: fenología, balance hídrico, rendimiento, años análogos, curva de cosecha, riesgo.
- **5 endpoints `/viz`:** `harvest-curve`, `kpis`, `analogs`, `backtest/frames`, `scenarios/compare`.
- Mapa: vistas **Mapa** y **Satélite** con lotes y semáforo (obligatorio). **Relieve 3D** y capa NDVI **visual** solo como extra si sobra tiempo.
- IA explicadora con validador de fidelidad y fallback.
- `?lang=es|en` y `?explain=false|true`.
- Bot de Telegram con **solo** `/registrar` y `/alerta`.
- Backtest 2023-2024.
- Test `tests/test_ai_faithfulness.py` y script de comparación sin IA vs con IA.

**Fuera (no implementar):**
- NDVI/SMAP **numérico** (nada de `services/satellite/`).
- Generación de **PDF**.
- Endpoints `/viz` extra: balance hídrico del lote, línea de tiempo, ventana de aplicación, mapa de calor, hectáreas por etapa, histograma de siembras, anomalía de lluvia, NDVI vs esperado.
- Comandos de bot distintos de `/registrar` y `/alerta`.
- Login, pagos, microservicios.

## 3. Principios (no negociables)

1. **Un cultivo (soya de verano), una zona (San Julián, configurable), una decisión.**
2. **Motor determinista primero, IA después.** Toda cifra sale del motor. El motor calcula **también las diferencias** (deltas, porcentajes); Claude **nunca hace aritmética**.
3. **Nada inventado sin etiqueta:** `data_origin: "real" | "simulated" | "assumption"` en datos y series.
4. **Incertidumbre visible:** volúmenes como rango en 3 escenarios (seco/normal/húmedo), nunca un número único.
5. **Verifica antes de usar:** coeficientes agronómicos, endpoints, límites y términos de uso de APIs y mapas se confirman en la fuente oficial; si no puedes, déjalo configurable y marcado `# VERIFICAR`.
6. El backend devuelve **niveles semánticos** (`green|yellow|red`), no colores.
7. Simple y demostrable. Si dudas entre más funciones y más pruebas, elige más pruebas.

## 4. Stack

| Capa | Tecnología |
|---|---|
| Lenguaje | Python 3.11+ |
| API | FastAPI + Uvicorn |
| Validación | Pydantic v2 |
| BD | SQLite + SQLAlchemy 2 |
| HTTP externo | httpx (async) + caché en disco |
| Datos | pandas, numpy |
| Geoespacial | shapely + pyproj |
| Bot | python-telegram-bot (v20+, async) |
| IA | SDK oficial de Anthropic; modelo vía `CLAUDE_MODEL` |
| Tests | pytest (con marcador `live` para pruebas contra Claude real) |
| Config | pydantic-settings + `.env` |

Frontend: fuera de alcance de este prompt. Se asume **MapLibre GL JS** (o Leaflet) para el mapa y un botón en el frontend que alterna `explain=false/true`.

## 5. Estructura de directorios

```text
agroclima-decide/
├── README.md                    # ver §16 (obligatorio y evaluable)
├── pyproject.toml
├── .env.example
├── .gitignore
├── config/
│   ├── agronomy.yaml            # fenología, Kc, Ky, umbrales, ciclo por defecto (todo con fuente)
│   ├── zones.yaml               # zonas: nombre, centro, bbox, vista inicial
│   └── map.yaml                 # basemaps, overlays, atribuciones
├── data/
│   ├── cache/                   # (no versionar)
│   ├── fixtures/
│   │   ├── climate/             # clima de respaldo para OFFLINE_MODE
│   │   ├── lots_simulated.json
│   │   └── ai_cases/            # casos dorados para pruebas de IA y comparación
│   └── agroclima.db             # (no versionar)
├── docs/
│   └── comparison.md            # generado por scripts/compare_baseline.py
├── app/
│   ├── main.py
│   ├── settings.py
│   ├── db.py
│   ├── models.py
│   ├── schemas.py
│   ├── i18n/
│   │   ├── __init__.py          # get_labels(lang), validación de lang
│   │   ├── es.json              # etiquetas de series, ejes, niveles, mapa
│   │   └── en.json
│   ├── api/
│   │   ├── deps.py              # parámetros comunes: lang, explain
│   │   ├── health.py
│   │   ├── zones.py             # GET /zones
│   │   ├── lots.py              # POST/GET/DELETE /lots
│   │   ├── map.py               # /map/*
│   │   ├── backtest.py          # POST /backtest/run
│   │   └── viz/
│   │       ├── zones.py         # harvest-curve, kpis
│   │       ├── analogs.py
│   │       ├── backtest.py      # frames
│   │       ├── scenarios.py     # compare
│   │       └── schemas.py       # sobre estándar de respuesta
│   ├── services/
│   │   ├── climate/
│   │   │   ├── base.py          # interfaz ClimateProvider
│   │   │   ├── open_meteo.py
│   │   │   ├── nasa_power.py
│   │   │   └── cache.py
│   │   ├── geo/
│   │   │   ├── geometry.py      # validar polígonos, área en ha, punto+ha → polígono
│   │   │   ├── geojson.py
│   │   │   └── basemaps.py      # lee map.yaml y arma la config (con labels por idioma)
│   │   ├── engine/
│   │   │   ├── phenology.py
│   │   │   ├── water_balance.py
│   │   │   ├── yield_model.py
│   │   │   ├── analogs.py
│   │   │   ├── harvest_curve.py
│   │   │   ├── scenarios.py     # corre motor base vs escenario y calcula deltas
│   │   │   └── risk.py
│   │   ├── viz/
│   │   │   └── builders.py      # resultados del motor → series con labels i18n
│   │   └── ai/
│   │       ├── explainer.py     # orquesta: JSON del motor → Claude → validación → respuesta
│   │       ├── prompts.py       # prompts del sistema, versionados, es/en
│   │       ├── faithfulness.py  # validador numérico (usado en producción Y en tests)
│   │       └── templates.py     # texto determinista de respaldo (es/en)
│   ├── bot/
│   │   ├── telegram_bot.py
│   │   └── handlers.py          # solo /registrar y /alerta
│   └── seed/
│       └── generate_lots.py     # ~200 lotes simulados con polígonos
├── scripts/
│   ├── fetch_history.py
│   ├── run_backtest.py
│   └── compare_baseline.py      # sin IA vs con IA sobre los mismos casos
└── tests/
    ├── test_phenology.py
    ├── test_water_balance.py
    ├── test_analogs.py
    ├── test_harvest_curve.py
    ├── test_scenarios.py
    ├── test_geometry.py
    ├── test_i18n.py
    ├── test_api.py
    └── test_ai_faithfulness.py  # ver §11 (pieza clave del Criterio B)
```

## 6. Arquitectura

```text
Telegram (/registrar, /alerta) ─┐
                                ▼
Panel web ──► FastAPI ─┬─► api/viz/* ──► services/viz/builders ─┐
 (mapa + gráficos      ├─► api/map ────► services/geo ──────────┤
  + botón explain)     └─► api/lots, zones, backtest            │
                                                                ▼
                              services/engine ──► services/climate ──► Open-Meteo / NASA POWER
                                    │                    └──► caché en disco / fixtures offline
                                    ▼
                                 SQLite
                                    ▼
          services/ai/explainer ──► Claude ──► faithfulness (valida cifras) ──► respuesta o fallback
```

## 7. Parámetros comunes de la API

Todos los endpoints `/viz` y `/map/config` aceptan:

| Parámetro | Valores | Default | Efecto |
|---|---|---|---|
| `lang` | `es` \| `en` | `es` | idioma de etiquetas (`meta.labels`), leyendas de mapa y explicación de IA |
| `explain` | `false` \| `true` | `false` | `false` = **solo datos crudos del motor** (sistema tradicional); `true` = agrega el bloque `explanation` de Claude |

Valor inválido de `lang` → 422 con mensaje claro. Las **claves y series son neutras al idioma** (`tons_normal`, `risk_level`); solo cambian los textos en `meta.labels` y `explanation`.

### 7.1 Sobre estándar de respuesta

```json
{
  "meta": {
    "zone": "san_julian",
    "lang": "es",
    "computed_at": "2026-11-29T00:00:00Z",
    "units": {"rain": "mm", "area": "ha", "tons": "t"},
    "labels": {"tons_normal": "Escenario normal", "risk_level": {"green": "Sin riesgo relevante"}}
  },
  "series": [],
  "data_sources": [{"name": "Open-Meteo", "kind": "real"}, {"name": "lotes", "kind": "simulated"}],
  "explanation": null
}
```

### 7.2 Contrato de `?explain=true` (la comparación sin IA vs con IA)

Con `explain=false`, `explanation` es `null` y el resto de la respuesta es **idéntico** al de `explain=true`. Con `explain=true`, `explanation` es:

```json
{
  "lang": "es",
  "diagnosis": "…qué está pasando, citando solo cifras del JSON…",
  "actions": ["…acción concreta 1…", "…acción concreta 2…"],
  "counterfactual": "…qué cambia si no se actúa / si ocurre el escenario…",
  "caveats": "…límites y supuestos (incluye datos simulados)…",
  "model": "<CLAUDE_MODEL>",
  "faithfulness": {"passed": true, "numbers_checked": 14, "unmatched": []},
  "fallback_used": false
}
```

Esto es lo que el frontend alterna en vivo frente al jurado: **mismos datos, con y sin interpretación accionable y contrafactual.**

## 8. Motor de cálculo

### 8.1 Fenología (`phenology.py`)
Entrada: `sowing_date`, `cycle_days`, fecha de consulta. Salida: etapa (`VE`, `V`, `R1-R2`, `R3-R4`, `R5-R6`, `R7-R8`) y fracciones del ciclo por etapa desde `agronomy.yaml`. Primera versión: días después de la siembra.

### 8.2 Balance hídrico (`water_balance.py`)
`ETo` diaria del proveedor (o Hargreaves/Penman-Monteith si falta); `ETc = Kc(etapa) × ETo` con Kc de FAO-56 (**verificar valores**); balance de cubeta con capacidad del suelo como parámetro (supuesto etiquetado); estrés diario `1 − ETa/ETc`.

### 8.3 Rendimiento (`yield_model.py`)
FAO-33: `1 − Ya/Ym = Ky × (1 − ETa/ETc)`, con Ky por etapa (**verificar en la fuente FAO**). `toneladas = hectáreas × rendimiento_base × factor`; `rendimiento_base` con fuente (CAO/Anapo) o `assumption: true`.

### 8.4 Años análogos (`analogs.py`)
Serie histórica 1981–hoy; curva de lluvia acumulada desde la siembra; distancia (RMSE normalizado) contra la misma ventana de cada año; **k=5** años más parecidos; clasificación seca/normal/húmeda por terciles. Los escenarios del resto de la campaña usan la lluvia de años secos, medianos y húmedos del conjunto análogo.

### 8.5 Curva de cosecha (`harvest_curve.py`)
Cosecha estimada por lote: `sowing_date + cycle_days`. Agrega por semana: `ha_harvest`, `tons_dry`, `tons_normal`, `tons_wet`, `dominant_stage`, `pct_ha_high_risk`.

### 8.6 Riesgo (`risk.py`)
Semáforo `green|yellow|red` por lote (umbrales en `agronomy.yaml`) y porcentaje de hectáreas por nivel por zona.

### 8.7 Escenarios (`engine/scenarios.py`)
Entrada: `zone_id` y `change` (`sowing_shift_days?`, `rain_pct?`, `dry_days?`). Corre el motor **dos veces** (base y simulado) y devuelve ambos resultados **más un bloque `deltas` ya calculado**: diferencia de toneladas por semana y total, cambio en semana pico, cambio en % de hectáreas en riesgo alto. **Claude solo cita estos deltas; nunca los calcula.**

## 9. Geometría de lotes y mapa

### 9.1 Geometría (`services/geo/geometry.py`)
- `point_buffer`: ubicación de Telegram + hectáreas → **cuadrado aproximado** (`assumption: true`).
- `simulated`: polígonos de los lotes sintéticos.
- `drawn` (polígono GeoJSON por API): **opcional**, solo si sobra tiempo.
- Reglas: WGS84 en la API; áreas calculadas en proyección métrica; rechazar geometrías fuera del `bbox` de la zona; advertir (no fallar) si el área difiere mucho de las hectáreas declaradas.

### 9.2 Vistas del mapa

| Vista | Prioridad | Fuente sugerida |
|---|---|---|
| **Mapa** (calles) | obligatoria | OpenStreetMap |
| **Satélite** | obligatoria | Esri World Imagery |
| **Relieve 3D** (tipo Google Earth) | extra | satélite + DEM con MapLibre GL JS |
| **Capa NDVI visual** | extra | NASA GIBS (solo overlay de teselas, sin valores) |

- Google Earth no se puede incrustar; las APIs de Google exigen clave y facturación. No usarlas por defecto.
- **Verifica términos de uso, atribución y límites** de cada proveedor; la atribución viaja en la config.
- Las URLs de teselas se dejan como `<plantilla>` hasta verificarlas en la fuente oficial.

### 9.3 Endpoints de mapa

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/map/config?zone=&lang=` | vistas, atribuciones, vista inicial, terreno/overlays si existen, leyenda de riesgo **traducida** |
| GET | `/map/zones/{id}/boundary.geojson` | contorno o bbox |
| GET | `/map/zones/{id}/lots.geojson` | FeatureCollection con `risk_level`, `stage`, `hectares`, `sowing_date`, `data_origin`, `geometry_source` |
| GET | `/map/zones/{id}/extent` | bbox para encuadrar |
| GET | `/map/overlays/ndvi?date=` | (extra) plantilla de teselas GIBS |

## 10. API de visualizaciones: solo 5 endpoints, impecables

| # | Visualización | Endpoint | Devuelve |
|---|---|---|---|
| 1 | **Curva de cosecha semanal** | `GET /viz/zones/{id}/harvest-curve` | `weeks[]` con `ha_harvest`, `tons_dry`, `tons_normal`, `tons_wet` |
| 2 | **Tarjetas KPI** | `GET /viz/zones/{id}/kpis` | ha en riesgo alto, semana pico, toneladas esperadas (rango), clasificación de campaña |
| 3 | **Campaña vs años análogos** | `GET /viz/analogs/{zone_id}` | serie actual + series de los k años parecidos + clasificación |
| 4 | **Replay 2023-2024** | `GET /viz/backtest/{id}/frames?step=week` | un frame por fecha: % de hectáreas por riesgo, alertas encendidas y riesgo por lote (para animar el mapa) |
| 5 | **Base vs escenario** | `POST /viz/scenarios/compare` | dos series alineadas + `deltas` + explicación opcional |

Soporte común: `?lang=`, `?explain=`, `?from=&to=`, `?scenario=dry|normal|wet` donde aplique. Cada endpoint con tests de esquema y de i18n.

Otros endpoints mínimos: `GET /health`, `GET /zones`, `POST /lots`, `GET /lots/{id}`, `DELETE /lots/{id}`, `POST /backtest/run`.

## 11. Capa de IA y prueba de fidelidad (Criterio B, 25 pts)

### 11.1 Flujo del explicador (`services/ai/explainer.py`)
1. Entrada: **solo** el JSON ya calculado por el motor (incluye los `deltas` precomputados).
2. Prompt del sistema (`prompts.py`, versión es/en): responder en el idioma pedido; usar **únicamente cifras presentes en el JSON**, escritas con **dígitos** (nunca en palabras); no hacer cálculos ni redondeos propios; decir cuando un dato es `simulated` o `assumption`; dar acciones concretas y un contrafactual; no dar diagnósticos ni dosis; recordar que es apoyo a la decisión y no reemplaza a un técnico.
3. Salida **estructurada** (JSON con `diagnosis`, `actions[]`, `counterfactual`, `caveats`), validada con Pydantic.
4. **Validador de fidelidad** (`faithfulness.py`) sobre cada texto de la salida:
   - Si pasa → respuesta con `faithfulness.passed: true`.
   - Si falla → **un reintento** indicándole al modelo las cifras no permitidas.
   - Si vuelve a fallar → **fallback determinista** (`templates.py`, es/en) con `fallback_used: true`.
5. Sin `ANTHROPIC_API_KEY` o con error de API → fallback determinista; la app nunca se cae por la IA.

### 11.2 Validador de fidelidad (`faithfulness.py`)
- **Extrae** todos los números del texto (enteros, decimales, porcentajes, rangos, miles) y **normaliza** formatos de ambos idiomas: `1.234,5` (es) y `1,234.5` (en), coma o punto decimal, `%`.
- **Conjunto permitido:** todos los valores numéricos del JSON de entrada, aplanado recursivamente, **incluyendo las partes numéricas de fechas** (año, mes, día) y los `deltas`.
- **Regla de coincidencia:** un número del texto es válido si es igual a algún valor del JSON **redondeado a los decimales con que aparece en el texto** (por ejemplo, `12.4` coincide con `12.43`). Tolerancia explícita y documentada.
- Devuelve `{passed, numbers_checked, unmatched[]}`.
- Es una **función pura** y se usa **tanto en producción como en los tests**, para que la prueba valide el mismo código que protege al usuario.

### 11.3 `tests/test_ai_faithfulness.py`

Debe correr en dos modos:

**Modo CI (siempre, sin red):** usa un `FakeLLM` que devuelve textos controlados.
- `test_faithful_text_passes`: texto con solo cifras del JSON → pasa.
- `test_invented_number_fails` (**control negativo**): se inyecta una cifra inventada → el validador la detecta y reporta en `unmatched`.
- `test_number_formats_es_en`: `1.234,5` y `1,234.5` se interpretan bien.
- `test_rounding_tolerance`: `12.4` pasa contra `12.43`; `12.9` no.
- `test_dates_and_years_allowed`: números de fechas presentes en el JSON no cuentan como inventados.
- `test_retry_then_fallback`: si el LLM falso miente dos veces, el explicador devuelve `fallback_used: true` y el texto de respaldo también pasa la validación.
- `test_deltas_are_precomputed`: el JSON del escenario trae `deltas`; el prompt prohíbe calcular.
- `test_both_languages`: los mismos casos pasan en `es` y `en`.

**Modo `live` (marcador `@pytest.mark.live`, requiere `ANTHROPIC_API_KEY`):** corre el explicador real de Claude sobre los **casos dorados** de `data/fixtures/ai_cases/` (curva de cosecha, KPIs, años análogos, un frame del backtest, un escenario; en `es` y `en`) y verifica que **cada salida pase el validador**. Se ejecuta con `pytest -m live -v`, **para mostrarlo pasando en vivo en el pitch**.

**Métricas que debe imprimir** (para el README y el pitch): casos ejecutados, tasa de fidelidad a la primera, reintentos usados, veces que se activó el fallback, y cifras inventadas detectadas. Reporta lo que realmente salga; **no inventes porcentajes**.

## 12. Comparación sin IA vs con IA (8 pts) — `scripts/compare_baseline.py`

- Toma los **mismos casos dorados** (`ai_cases/`) y para cada uno llama al motor con `explain=false` (**tradicional: solo datos crudos**) y con `explain=true` (**con IA**).
- Genera `docs/comparison.md` con una tabla por caso y criterios **objetivos y medibles por código**:

| Criterio | Cómo se mide |
|---|---|
| Entrega acciones concretas | `actions` no vacío |
| Entrega contrafactual | `counterfactual` no vacío |
| Declara supuestos y datos simulados | `caveats` menciona `simulated`/`assumption` cuando el JSON los contiene |
| Cifras verificadas | resultado del validador de fidelidad |
| Idioma | mismo caso en `es` y `en` |
| Anticipación de la alerta (backtest) | días entre la primera alerta del motor y el hecho documentado de la sequía (calculado, no supuesto) |

- No se afirman mejoras que el script no pueda medir; lo cualitativo se describe como tal.
- El script usa el mismo validador y el mismo fallback.

## 13. Ética y uso responsable (10 pts)

Implementar y **documentar en el README**:

1. **Minimización de datos:** `owner_ref` es el id de chat de Telegram (o un hash); no guardar nombres, teléfonos ni datos que no se usen. Ubicación solo para crear el lote.
2. **Consentimiento y borrado:** el bot avisa al registrar qué datos guarda y para qué; existe `DELETE /lots/{id}` y se documenta cómo pedir el borrado.
3. **Transparencia de origen:** todo dato lleva `real|simulated|assumption`; la demo declara que los lotes son simulados y que el registro por Telegram es real.
4. **IA acotada:** no inventa cifras (validador), no da diagnósticos ni dosis, y siempre recuerda que apoya la decisión de un humano.
5. **Incertidumbre honesta:** rangos en tres escenarios; el backtest demuestra *anticipación climática*, **no** pérdidas por municipio (no hay rendimientos locales por lote); polígonos `point_buffer` se muestran como aproximación.
6. **Acceso y sesgos:** Telegram requiere smartphone y conexión; documentarlo como limitación. Los coeficientes agronómicos son de referencia y requieren calibración local.
7. **Seguridad básica:** claves solo en variables de entorno; sin secretos en el repositorio.

## 14. Bot de Telegram (solo dos comandos)

- **`/registrar`**: flujo guiado de tres pasos: **ubicación → hectáreas → fecha de siembra**. El **ciclo de la variedad no se pregunta**: se usa `default_cycle_days` de `agronomy.yaml`, marcado `assumption: true`. Crea el lote con `geometry_source: "point_buffer"`. Al inicio informa qué datos se guardan (§13).
- **`/alerta`**: devuelve el estado del lote del usuario (etapa, nivel de riesgo y qué significa), con explicación de IA si hay clave (idioma por defecto `es`; `en` si el cliente de Telegram lo indica) y fallback determinista si no.
- El bot **no tiene lógica agronómica**: llama a los mismos servicios que la API.

## 15. Datos simulados y backtest

- `seed/generate_lots.py`: ~200 lotes en San Julián con **polígonos** (rectángulos de tamaño realista, sin superposición), siembras concentradas en una ventana (parámetros en archivo), hectáreas variables. `source: "simulated"`.
- **Backtest 2023-2024** (`run_backtest.py`): clima real de San Julián (oct 2023 – abr 2024); ejecuta el motor día a día **solo con datos disponibles hasta cada fecha**; registra cuándo se encienden alertas amarilla/roja y el % de hectáreas en riesgo; guarda el riesgo de cada lote por fecha para animar mapa y slider; compara con el hecho documentado (135.000 ha afectadas en julio de 2024 en San Julián, Cuatro Cañadas y Pailón).
- La app debe funcionar con `OFFLINE_MODE=true` usando fixtures (clave para la demo).

## 16. README.md (evaluable) — contenido obligatorio

1. Resumen, reto elegido y línea del reto.
2. Cómo ejecutar (instalación, `.env`, `pytest`, `pytest -m live`).
3. Arquitectura (diagrama simple).
4. **Tabla comparativa Sin IA vs Con IA**, tomada de `docs/comparison.md` (resultados reales del script).
5. **Evidencia de IA:** cómo funciona el validador de fidelidad y las métricas que imprime el test.
6. **Ética y limitaciones** (§13).
7. **Estimación de costos operativos post-evento** (10 pts): tabla con **fórmulas y supuestos explícitos**, sin cifras inventadas. Incluir: costo de la API de Claude por explicación (tokens medios medidos en las pruebas × precio vigente, **verificado en la página oficial**) por número de consultas al mes; hosting del backend y base de datos; costo de teselas/mapas si superan el plan gratuito; Telegram (verificar condiciones); horas de mantenimiento y de calibración agronómica local. Mostrar costo mensual en al menos tres escenarios de uso (piloto, un acopio, varias zonas).
8. **Declaración de uso de IA (transparente):** qué herramientas de IA se usaron (Claude y Antigravity, y cualquier otra) y para qué; **qué diseñó y decidió el equipo** (elección del reto, enfoque de la curva de cosecha, alcance, reglas agronómicas, umbrales, estrategia de validación). Debe ser veraz: **el equipo la revisa y completa**, no la inventa el agente.
9. Datos y fuentes (qué es real, simulado, supuesto) y licencias/atribuciones.
10. Equipo.

## 17. Historial de commits y Code Freeze

**Reglas:** prohibido un único commit masivo; commits pequeños y frecuentes; **Code Freeze 30 minutos antes del pitch** (verificar la hora exacta en las reglas del evento).

**Cómo trabajar:**
- Al **terminar cada módulo con sus tests en verde**, hacer un commit propio con `git add` de **solo** los archivos de ese módulo. Mensajes en español, formato `tipo: descripción` (`feat`, `test`, `docs`, `chore`).
- No reescribir el historial (`rebase`, `--force`, `squash`).
- No versionar `.env`, `data/cache/` ni `data/agroclima.db`.

**Commits sugeridos (uno por módulo, ordenados):**

| # | Módulo | Mensaje de ejemplo |
|---|---|---|
| 1 | Esqueleto | `chore: esqueleto FastAPI, settings, BD y /health` |
| 2 | Clima y caché | `feat: proveedores Open-Meteo y NASA POWER con caché y fixtures offline` |
| 3 | Motor FAO | `feat: fenología, balance hídrico y modelo de rendimiento con tests` |
| 4 | Análogos y curva | `feat: años análogos y curva de cosecha con tres escenarios` |
| 5 | Escenarios | `feat: motor de escenarios con deltas precalculados` |
| 6 | Geo y datos simulados | `feat: geometría de lotes y generador de datos simulados` |
| 7 | Mapa | `feat: configuración de mapa y GeoJSON de lotes` |
| 8 | i18n | `feat: soporte lang es/en en etiquetas y mapa` |
| 9 | Viz | `feat: endpoints /viz de curva, KPIs y análogos` |
| 10 | Backtest | `feat: backtest 2023-2024 y frames para replay` |
| 11 | Escenarios viz | `feat: /viz/scenarios/compare` |
| 12 | IA | `feat: explicador con validador de fidelidad y fallback` |
| 13 | Test de IA | `test: pruebas de fidelidad (CI y live) con casos dorados` |
| 14 | Comparación | `feat: script de comparación sin IA vs con IA` |
| 15 | Bot | `feat: bot de Telegram con /registrar y /alerta` |
| 16 | README | `docs: README con tabla comparativa, ética, costos y declaración de IA` |

## 18. Plan de 12 horas

| Horas | Trabajo | Entregable verificable |
|---|---|---|
| 0–1 | Esqueleto, config, BD, `/health` | commit 1 |
| 1–2.5 | Clima + caché + fixtures offline | commit 2 |
| 2.5–4.5 | Motor FAO (fenología, balance, rendimiento) + tests | commit 3 |
| 4.5–6 | Análogos, curva de cosecha, escenarios | commits 4–5 |
| 6–7 | Geo, datos simulados, mapa, i18n | commits 6–8 |
| 7–8.5 | 5 endpoints `/viz` + backtest | commits 9–11 |
| 8.5–10 | IA explicadora + validador + **test de fidelidad** + comparación | commits 12–14 |
| 10–11 | Bot (`/registrar`, `/alerta`) | commit 15 |
| 11–12 | README, métricas reales, ensayo del pitch | commit 16 |
| Pitch −30 min | **Code Freeze** | etiqueta `v1.0-freeze` |

Si el tiempo aprieta, el orden de recorte es: relieve 3D y capa NDVI → bot → endpoints `/viz` de análogos y KPIs (los dos más baratos de rehacer en el frontend) → resto. **Lo único que no se recorta:** motor + curva de cosecha + mapa de lotes con semáforo + backtest + explicador con test de fidelidad + README.

## 19. Variables de entorno (`.env.example`)

```text
ANTHROPIC_API_KEY=
CLAUDE_MODEL=claude-sonnet-5-5
TELEGRAM_BOT_TOKEN=
DEFAULT_ZONE=san_julian
DEFAULT_LANG=es
DATABASE_URL=sqlite:///data/agroclima.db
CACHE_DIR=data/cache
OFFLINE_MODE=false
# Solo si un proveedor de mapas lo exige:
MAP_PROVIDER_KEY=
```

## 20. Criterios de aceptación

- `pytest` pasa sin red; `pytest -m live` pasa con clave y se puede mostrar en vivo.
- `test_invented_number_fails` demuestra que una cifra inventada **se detecta**.
- Mismo endpoint con `explain=false` y `explain=true` devuelve **los mismos datos**; con `true` agrega `explanation` (acciones + contrafactual + `faithfulness`).
- `?lang=en` traduce `meta.labels`, `/map/config` y la explicación; `?lang=xx` devuelve 422.
- `/map/zones/san_julian/lots.geojson` es un GeoJSON válido con `risk_level` y `data_origin`.
- `/viz/zones/san_julian/harvest-curve` responde en pocos segundos (con caché) con rango seco/normal/húmedo.
- El backtest 2023-2024 genera frames reproducibles y alertas con fecha.
- `OFFLINE_MODE=true` funciona con fixtures.
- Historial de **al menos 12 commits pequeños**, sin un commit masivo; etiqueta `v1.0-freeze` antes del Code Freeze.
- README con los 10 puntos de §16.

## 21. Cómo quiero que trabajes

- Responde y comenta el código en **español**.
- **Primero muestra un plan corto** y espera mi confirmación.
- Iteraciones pequeñas: tras cada una, dime **cómo ejecutarla y probarla** y **propón el commit** (archivos y mensaje) antes de hacerlo.
- Si falta un dato, pregunta **una sola cosa a la vez** o asume algo razonable y márcalo como supuesto.
- Verifica en la fuente oficial los endpoints, términos, precios y valores marcados `# VERIFICAR`; si no puedes, dilo en lugar de suponer.
- No agregues dependencias ni funciones fuera de este documento sin avisarme.
- No inventes métricas, costos ni resultados: todo número del README debe salir de una ejecución real o de una fórmula con supuestos explícitos.
- Las claves van solo en variables de entorno.

**Para empezar:** confirma en pocas líneas que entendiste el alcance recortado y las prioridades de la rúbrica, y muéstrame el plan de los pasos 1 y 2.
