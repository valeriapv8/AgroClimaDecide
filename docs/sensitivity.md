# Análisis de Sensibilidad – AgroClima Decide

- **Caso de referencia:** San Julián (`-16.910497, -62.6153727`), siembra `2023-11-15`, ciclo `115` días, corte `as_of_date = 2024-02-15`.
- **Clasificación de campaña (`as_of_date`):** `dry` (lluvia observada: `401.90 mm`, Q33=`462.37`, Q67=`607.73`).
- **Años análogos (k=5):** 1983 (RMSE=24.6 mm), 1991 (RMSE=25.7 mm), 2016 (RMSE=27.0 mm), 1992 (RMSE=27.5 mm), 2002 (RMSE=30.1 mm)

## Tabla de sensibilidad (`yield_factor` observado hasta `as_of_date`)

| Experimento | yield_factor | Delta_vs_base_% | Percentil_hist_% | Posicion |
| --- | --- | --- | --- | --- |
| Base (Open-Meteo, AWC=100, Ky=100%) | 0.3237 | 0.0 | 0.0 | 1/43 |
| AWC = 80 mm | 0.2759 | -14.75 | 0.0 | 1/43 |
| AWC = 120 mm | 0.3838 | 18.59 | 0.0 | 1/43 |
| Ky R1-R6 (-20%) | 0.4311 | 33.18 | 0.0 | 1/43 |
| Ky R1-R6 (+20%) | 0.229 | -29.24 | 0.0 | 1/43 |
| Fuente: NASA POWER + ET0 Hargreaves (aprox.) | 0.3093 | -4.44 | 11.9 | 6/43 |

## Correlación de lluvia Open-Meteo vs. NASA POWER (2023-10-01 a 2024-04-30)

- **Diaria (1 día):** `0.2510`
- **Acumulada 7 días:** `0.4671`
- **Acumulada 10 días:** `0.6652`

## Calendario de etapas (caso de referencia)

- `VE`: `2023-11-15` → `2023-11-23` (Kc=0.4, Ky=0.2)
- `V`: `2023-11-24` → `2023-12-21` (Kc=0.7, Ky=0.4)
- `R1-R2`: `2023-12-22` → `2024-01-08` (Kc=1.1, Ky=0.85)
- `R3-R4`: `2024-01-09` → `2024-01-31` (Kc=1.15, Ky=1.0)
- `R5-R6`: `2024-02-01` → `2024-02-21` (Kc=1.1, Ky=1.0)
- `R7-R8`: `2024-02-22` → `2024-03-09` (Kc=0.5, Ky=0.2)

## Rendimiento computacional (curva de cosecha)

- **200 lotes sintéticos (agrupados por fecha de siembra):** `17.570 s` (`7` semanas).
