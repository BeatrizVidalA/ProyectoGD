# Fase 2 — Análisis y modelos (T08–T13)

**Estado:** código integrado; pruebas sintéticas ejecutadas. Primera ejecución histórica
de P1–P7 exitosa en commit `9440d98498711f12d3da0f08009be3ea462db36e`.
La última versión requiere nueva aceptación histórica; no publicar resultados heredados.

## Evidencia histórica

- Fase 1: 4.287.473 registros originales, 1.143 reportes, cinco esquemas, 4.287.374 hechos;
  19 duplicados coherentes y 80 grupos contradictorios en cuarentena. Chile coincide con
  main en 30-06-2020 y 09-03-2023, y la transición del 20-05-2020 conserva las 17 regiones/Unknown.
  Ejecución: https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46292821384
- Primera ejecución analítica P1–P7: https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46293614454
  Los 965 casos de múltiples nacionales fueron exclusivamente Puerto Rico: sus municipios
  compartían ISO PRI y habían sido tratados como nacionales. Se corrige la prioridad de
  Admin2 sobre la condición de dependencia; nueva prueba de regresión. Se exige cero casos
  en la aceptación histórica. Se mantienen dominios ISO independientes y no se presume
  equivalencia con conteo de estados soberanos.
- Pruebas con consulta real DuckDB y clasificación PRI: 20/20 en
  https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46294007451.
  Incluyen alteración de registros futuros, confirmando igualdad de pronóstico y alerta al corte.
  Esto no implica una validación prospectiva clínica.

## T08 — Contrato de métricas

`src/metricas.py`: diario analítico derivado de acumulados consecutivos no negativos,
sin interpolación ni clipping de retrocesos a cero. Los ceros son válidos.
La serie original del DW conserva diferencias firmadas y trazabilidad. MA7 por siete
días calendario, al menos cuatro días válidos. Registro de exclusiones por fecha,
ISO y variable (conocimiento retrospectivo). Población de referencia válida o tasa NULL.
La protección pública corresponde a fase C.

## T09 — P1–P4

- P1: última fila al corte y fecha de observación visible, no máximo histórico.
  Se amplía a los 12 países soberanos sudamericanos; las tasas no representan
  infecciones totales reales, sino notificaciones.
- P2: cambio neto firmado entre 31-05-2020 y 09-03-2023. Si falta un extremo,
  la métrica no se calcula. Unknown fuera del ranking regional.
- P3: días pareados válidos en ambas variables antes de segmentar; CFR mensual y
  por tramos con denominador positivo. Vacunación no observada no se representa como 0.
- P4: CSV de calidad nuevo, nunca valores fijos. Índice heurístico.
- Primer recálculo (no versión definitiva): Biobío 309,2 fallecidos/100k, puesto 10;
  CFR chilena 2,49 % y 0,62 % en los respectivos tramos. Comparaciones descriptivas.

## T10 — P5

KMeans sobre incidencia semanal media por 100k normalizada por el máximo de
cada país. Semanas con al menos cuatro días válidos; cohorte >=100.000 casos
con cobertura >=65%; semanas comunes >=80%; mediana de cada semana para faltantes
residuales sólo dentro del clustering. Semilla 42, n_init=10, k=2..6,
selección por silueta; exportación de matrices, asignaciones, centroides y grupos.
PCA sólo para visualizar. Sesgo del filtro hacia países grandes, sin causalidad;
etiquetas arbitrarias. Primera ejecución: k=2, silueta 0,183, 131 países y 155 semanas.
`verificar_analisis.py` vuelve a ajustar KMeans y compara las asignaciones (ARI=1 esperado).

## T11 — P6 pronóstico

Corte inclusivo, horizonte 14 días. MA7 basal, Holt amortiguado y fallback explícito.
Mínimo 28 observaciones válidas y cuatro de los últimos siete días. Imputación
limitada sólo en entrenamiento, segmento continuo final; se indica su cantidad.
Realidad alineada por fecha, sin imputación. MAE, MAPE con max(real,1),
MAPE sobre positivos y WMAPE; los ceros pueden inflar MAPE con piso 1.
Cinco cortes: 15-09-2020, 15-03-2021, 01-12-2021, 15-01-2022, 01-02-2022.
Banda residual descriptiva, no intervalo calibrado. Diciembre no predice el pico
de febrero. Demostración de enero con 14 días reales frente al pronóstico.

## T12 — Alerta

MA7 causal, variación >=30%, incidencia >=6/100k; denominador previo positivo y
población válida o estado no_evaluable. Episodios, no cada día consecutivo.
Picos calculados retrospectivamente, sensibilidad 14/28/42/100 días,
ventana simétrica para seguimiento y censura de observaciones insuficientes.
Asociación a picos no significa identificar una variante. Umbrales retrospectivos.
Resultados detallados en `p6_alertas.json`.

## T13 — P7 y restricciones

P7 usa tabla vacunacion en el DW, semana completa de fallecimientos y
última cobertura conocida al domingo, caducidad 28 días; nunca bfill ni
cero inventado. Spearman para lag 0..8 con número de pares, sin p-valores
que presuponen independencia temporal. Antes/después de 50% usa sólo semanas
con ambas métricas disponibles. No identifica causalidad. OxCGRT usa mismo
contrato analítico; OWID_KOS homologado a XKS.

## Reproducibilidad

```bash
python -m unittest discover -s tests -v
python src/descargar_reportes.py
python src/ingesta.py --sin-medicion
python src/territorios.py
python src/construir_dw.py
python src/calidad.py
python src/verificar_historico.py
python src/analisis_p1_p6.py
python src/p7_vacunacion.py
python src/analisis_restricciones.py
python src/verificar_analisis.py
```

El notebook Hito 3 genera/lee las mismas salidas. Se limpiaron sus outputs
antiguos: debe ejecutarse de nuevo. El dashboard adoptó el contrato común y
comparación temporal alineada; privacidad, mapa regional, integración y
documentación final quedan en fase C/D. No se ha fusionado ninguna rama.
Asistencia ChatGPT declarada; actualizar contribuciones reales al cierre.
