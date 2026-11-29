# AgroClima Decide

**Apoyo a la decisión agroclimática para productores y técnicos de Santa Cruz**

Prototipo para el **Hackathon Regional 2026 – Sede Santa Cruz**, desarrollado para el **Reto 2: Producir con más certeza, decidir bien en el campo**.

> *El nombre es provisional; cámbialo por el de tu equipo.*

---

## El reto

El hackathon plantea dos retos abiertos. Cada equipo elige uno, acota un problema concreto y construye un prototipo funcional con IA que muestre cómo resolverlo. No hay que resolver todo el reto: basta con una parte, bien resuelta y bien probada.

Elegimos el **Reto 2**:

> ¿Cómo puede quien produce en Santa Cruz, en agricultura o ganadería, grande o pequeño, decidir mejor qué hacer, cuándo y con qué recursos, para perder menos y producir de forma más estable aunque el clima y los costos cambien?

El contexto que da el propio reto: en tres años el departamento vivió una sequía histórica (2023-2024), semanas secas seguidas de inundaciones (verano 2025-2026) y una cosecha récord. Quien decide cuándo sembrar, aplicar o cosechar lo hace con poca anticipación.

## Nuestra línea del reto

El hackathon pide definir el proyecto en una sola línea:

> Ayudamos a **técnicos o productores medianos de soya** a **decidir cuándo sembrar, aplicar o cosechar** en **un municipio concreto (San Julián)**, y lo comprobamos con **datos climáticos históricos, usando la campaña de verano 2023-2024 como caso de prueba**.

| | |
|---|---|
| **Usuario** | Técnico/asesor o productor mediano de soya |
| **Caso** | Soya de verano, municipio de San Julián (configurable) |
| **Decisión que mejoramos** | Cuándo sembrar, aplicar o cosechar según el clima |
| **Cómo lo comprobamos** | Reconstruyendo la campaña 2023-2024 y mostrando qué habría recomendado la herramienta y cuándo |

## El problema

Santa Cruz es uno de los principales núcleos agroproductivos de Bolivia (soya, maíz, sorgo, trigo, girasol, caña de azúcar). Sus ciclos dependen de la lluvia, la temperatura y la humedad del suelo en cada etapa del cultivo, y la variabilidad climática puede alejar lo producido de lo planificado.

La dificultad está en **consolidar, interpretar y relacionar información agroclimática de forma localizada y oportuna**, y conectarla con la etapa en que está cada cultivo. Eso aumenta la incertidumbre al decidir cuándo sembrar, aplicar o cosechar, y al estimar cuánta materia prima llegará al acopio y la agroindustria.

### Evidencia

- Según la CAO, la producción agrícola departamental bajó de ~17,33 millones de toneladas (2023) a 14,37 millones (2024): **−17,07 %**. La superficie cultivada pasó de 3,09 a 2,76 millones de hectáreas (**−10,83 %**).
- En la campaña de verano 2023-2024 los rendimientos cayeron: **soya −36,54 %**, **sorgo −30,96 %**, **maíz −20,72 %**.
- En julio de 2024 se reportaron **más de 135.000 hectáreas** afectadas por sequía en San Julián, Cuatro Cañadas y Pailón.
- Según el Harvard Growth Lab, los rendimientos de soya de Bolivia son entre 20 % y 60 % menores que los de sus vecinos.

## La solución

Una herramienta que **cruza datos climáticos localizados con la etapa del cultivo** y devuelve **alertas y recomendaciones sencillas** en lenguaje claro. Por ejemplo:

> *"Riesgo de déficit hídrico en los próximos días. Conviene postergar la aplicación."*

La IA se usa para **interpretar los datos y explicar cada recomendación** con los números que la respaldan, de modo que un productor o técnico pueda entenderla y decidir.

### Qué hace el prototipo

1. Obtiene datos climáticos del municipio (histórico y pronóstico corto).
2. Estima la etapa del cultivo a partir de la fecha de siembra.
3. Evalúa reglas de riesgo simples y explicables: déficit hídrico, exceso de lluvia, ventana de aplicación y ventana de cosecha.
4. Muestra un panel con semáforo de riesgo (verde, amarillo, rojo) y gráficos de lluvia y temperatura.
5. Genera una explicación en lenguaje claro de por qué se recomienda cada acción.
6. Incluye un **modo caso de prueba** que reproduce la campaña 2023-2024 para mostrar qué habría pasado de anticiparse.

### Qué NO hace

- No cubre todos los cultivos ni todo el país: un cultivo, un municipio, una decisión.
- No reemplaza al técnico agrónomo; es **apoyo a la decisión**.
- No inventa datos: lo que no se pudo obtener se marca como supuesto.

## Usuarios

- **Principal:** técnico o asesor de cooperativa, gremio o municipio, y productor mediano que decide con poco acceso a asistencia técnica.
- **Secundario:** acopio y agroindustria, que necesitan saber cuánto y cuándo llegará la producción. El mismo panel permite ver el riesgo esperado por zona.

## Datos

Fuentes abiertas consideradas (a confirmar cobertura y licencia):

- **NASA POWER:** clima histórico diario por coordenadas.
- **Open-Meteo:** histórico y pronóstico.
- **CHIRPS:** precipitación histórica estimada por satélite.
- **CAO y Anapo:** datos públicos de rendimientos y superficies para contextualizar la campaña 2023-2024.

## Validación con el sector

Las cifras muestran que hubo pérdidas por clima, pero no prueban por sí solas que falte información integrada. Por eso validamos con personas que viven el problema (productor, técnico de cooperativa, Anapo/CAO) preguntando:

- ¿Cómo deciden hoy cuándo sembrar o aplicar?
- ¿Qué datos usan?
- ¿Qué decisión les gustaría tener más clara?
- ¿Les serviría una alerta como esta?

*Resultados de la validación: (completar)*

## Instalación y uso

*(Completar cuando el prototipo esté construido: requisitos, instalación, variables de entorno y cómo ejecutarlo.)*

```bash
# ejemplo, ajustar al stack final
git clone <repositorio>
cd agroclima-decide
```

## Limitaciones y próximos pasos

- Las reglas de riesgo son simples y deben ajustarse con criterio agronómico.
- Ampliar a otros cultivos (maíz, sorgo, trigo) y otros municipios.
- Incorporar ganadería (manejo de pasturas y carga animal), también parte del Reto 2.
- Registro de lo hecho en cada campaña para aprender de ello.

## Equipo

*(Completar: nombres e integrantes.)*

---

Hackathon Regional 2026 – Sede Santa Cruz · Reto 2: Producir con más certeza
