# Fase 1 — Fundamentos y calidad

Rama aislada: `cierre-hito3`, a partir de `Luis` (commit de referencia
`638cdc58047fb10d86a981b864db87563d391efb`). No se fusionan ramas sin aprobación.
Los números históricos de Luis y main son referencias para reconciliación,
no resultados de la reconstrucción actual.

## Decisiones T01–T07

| Tarea | Implementación | Evidencia |
|---|---|---|
| T01 | `validar_dw.py` bloquea errores estructurales antes de publicar; unittest y CI | Pruebas sintéticas y log del workflow |
| T02 | Inventario por calendario, cabeceras y filas CSV; manifiesto SHA-256 por archivo; reemplazo atómico | Manifiestos de cada fuente y pruebas de caché |
| T03 | Archivo, ordinal de registro, SHA-256 y detalle JSON de conversiones inválidas | `v_linaje`, `v_incidencias_conversion` |
| T04 | UID y metadatos, claves normalizadas ambiguas sin UID forzada; todas las alternativas preservadas | `grupos_observados`, `v_balance_filas` |
| T05 | Padres observados por dominio ISO y estado, subtotal preferido sobre hijos; población UID | `v_rollup_territorial`, `v_nacional_acum` |
| T06 | Deltas firmados entre observaciones; diarios sólo entre fechas consecutivas | `dias_desde_anterior`, `delta_confirmed`, `delta_deaths` |
| T07 | Cotejo calculado y penalizaciones relativas | `calidad.py`, reportes JSON y CSV nuevos |

### Semántica de cuarentena

Cada clave lógica territorio-fecha conserva un registro de hecho, incluso si sus
métricas principales se aíslan. Cuando casos/fallecidos discrepan (incluido NULL),
ambas métricas se dejan NULL; la fila original de cada alternativa se conserva en
`observacion_mapa`. Si sólo hay desacuerdo en atributos secundarios, se aíslan
recuperados, activos y tasas JHU. La selección técnica de un representante
determinista no prueba la veracidad de sus cifras. El conteo de hechos incluye
las claves en cuarentena: no equivale al número de hechos con valores utilizables.

Un subtotal nacional tiene prioridad sobre las regiones y condados, por día.
Un subtotal regional tiene prioridad sobre sus hijos observados. No se mezcla
un numerador de un nivel con el denominador de otro, ni se reemplaza una métrica
nacional NULL con una suma subnacional. Si hay varios registros nacionales de un
ISO en el mismo día, el agregado se marca como ambiguo y se deja NULL. Los
territorios dependientes con ISO propio según UID se consideran dominios separados.
La población nacional se toma de la referencia UID nacional o de una fila
nacional válida; si no se dispone de ella, se mantiene NULL en vez de sumar
poblaciones posiblemente superpuestas. Los vínculos territoriales no resueltos
requieren revisión sobre datos reales.

### Calidad

Penalizaciones máximas: retrocesos 30, brechas nacionales 20, fallecidos>casos 20,
negativos 15, CFR>100 15. Se aplican a tasas relativas con saturación al 5%,
5%, 1%, 0,1% y 1%, respectivamente. Son umbrales heurísticos de priorización,
no una medida calibrada de exactitud epidemiológica. El cotejo global JHU contra
el agregado ISO3 del DW informa diferencias parciales y número de países con NULL:
los alcances pueden ser distintos. No confundir diferencias con errores sin
reconciliar entidades especiales, cambios de identidad y correcciones de fuente.

### Pruebas y ejecución

```bash
python -m unittest discover -s tests -v
python src/descargar_reportes.py
python src/ingesta.py --sin-medicion
python src/territorios.py
python src/construir_dw.py
python src/calidad.py
python src/verificar_historico.py
```

La primera ejecución de 9 pruebas y la siguiente de 12 pruebas sintéticas fueron
exitosas en GitHub Actions. Evidencia de la segunda:
https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46292602831
(commit `ee1982ec540006ad6d87ace9ff3e0efe39bc1f7e`). No representan una ejecución
histórica completa. El workflow también contempla reconstrucción explícita mediante
un commit con marcador `[historico]` en el PR de esta rama. La evidencia reciente
se guarda separada de los resultados antiguos; revisar su estado antes de publicar
conclusiones. Los hashes de archivos existentes sin manifiesto documentan la caché
encontrada, no autentican retroactivamente su origen.

### Pendientes y límites

- Revisar evidencia histórica: 1.143 reportes, cinco esquemas, balance, Chile y
  transición territorial, cobertura de fuentes, denominadores y conflictos.
- No asumir conteos territoriales ni rankings anteriores. Regenerar P1–P7,
  notebooks, dashboard, documentos y paquete en las fases siguientes.
- Supresión pública y pruebas de integración del producto corresponden a fase C.
- Actualizar el diccionario y los informes completos tras obtener las mediciones
  definitivas. El plazo actualizado es 02-12-2026 23:59, con video de hasta 10
  minutos en vez de defensa presencial; el enlace deberá aparecer en README y EVA.
- Se utilizó asistencia de ChatGPT para implementar los cambios, pruebas y
  documentación de esta rama. La contribución real de cada integrante debe
  declararse en el cierre.
