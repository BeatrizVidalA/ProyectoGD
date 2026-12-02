# Contribuciones — Sala de crisis COVID-19

Proyecto semestral IN1232C · Gestión de Datos · 2026-2  
Entrega: 02-12-2026, 23:59.

## 1. Organización y aportes del equipo

El equipo de cuatro integrantes trabajó sin una asignación rígida de roles. Por ello,
los aportes se describen por actividades efectivamente identificadas y no mediante
una división artificial de los componentes técnicos del proyecto.

| Integrante | Aportes identificados |
|---|---|
| Luis Parra Espinosa (luxoparra) | Coordinación del cierre técnico, definición de prioridades, revisión de los cambios, comprobación del funcionamiento del tablero en Windows y distribución de materiales de ejecución y preparación del video. El historial registra también la incorporación de la versión del Hito 3 en la rama Luis, con asistencia de IA. |
| BeatrizVidalA (nombre completo por confirmar) | Incorporación de archivos y materiales del proyecto al repositorio, registrada en el historial de GitHub. Otros aportes individuales por confirmar. |
| Integrante 3 (nombre por completar) | Aportes individuales por confirmar; sin rol exclusivo asignado. |
| Integrante 4 (nombre por completar) | Aportes individuales por confirmar; sin rol exclusivo asignado. |

Los entregables se organizaron por hitos: exploración de datos, construcción de la
plataforma y análisis histórico, modelos, tablero e informes. El equipo informa
que el video explicativo está preparado. Los bloques de exposición no representan
autoría exclusiva sobre el código mostrado. Antes de entregar, confirmar los
nombres completos y los aportes efectivos de cada integrante, incluida su
intervención en el video. El historial por sí solo no permite determinar todos
los aportes individuales, particularmente cuando se trabajó con una identidad
compartida o con herramientas de IA.

## 2. Uso de herramientas de IA generativa

De acuerdo con la sección 8 del enunciado, se declara el uso de herramientas
de IA generativa como apoyo al desarrollo, aprendizaje y aseguramiento de
calidad del proyecto.

- **Orca/OpenCode (GLM) y Codex (OpenAI), hitos iniciales:** apoyo en la planificación,
  estructura del repositorio, exploración, generación y revisión de código,
  implementación de la plataforma de datos, documentación y pruebas de integridad.
- **OpenCode (Pulse Alpha Free), Hito 3:** apoyo en la generación y revisión de
  código de ingesta, DW, calidad, modelos y tablero, así como en documentación
  técnica y comprobaciones de funcionamiento.
- **ChatGPT, cierre del proyecto:** apoyo para contrastar el desarrollo con el
  enunciado, detectar inconsistencias, priorizar mejoras, explicar decisiones
  de arquitectura y metodología, interpretar resultados y preparar materiales
  de aprendizaje y el guion del video. También generó e implementó directamente,
  con autorización, modificaciones sustanciales del código y la documentación
  en la rama `cierre-hito3`, incluyendo ingesta, DW, calidad, análisis P1–P7,
  pronóstico, alerta, protección de datos, dashboard, pruebas y empaquetado.

El apoyo se orientó especialmente a la reproducibilidad, la trazabilidad de
los datos, la detección de errores, la prevención del doble conteo y la
verificación de ausencia de fuga temporal. Se utilizaron pruebas automatizadas
y ejecuciones sobre el conjunto histórico real para comprobar los resultados
de las modificaciones, en lugar de aceptar las respuestas de IA sin validación
técnica. El funcionamiento del dashboard también se comprobó localmente en
Windows por Luis.

La asistencia de IA incluyó generación e implementación de código, no sólo
consultas conceptuales. El equipo asume la responsabilidad de revisar,
comprender y comunicar los resultados entregados. Las pruebas automatizadas
no equivalen a una acreditación de comprensión individual.

## 3. Evidencia y trazabilidad

- [Historial del proyecto y modificaciones de cierre](https://github.com/BeatrizVidalA/ProyectoGD/commits/cierre-hito3/).
- [Comparación de la versión Luis con el cierre](https://github.com/BeatrizVidalA/ProyectoGD/compare/Luis...cierre-hito3).
- [Pull request de cierre](https://github.com/BeatrizVidalA/ProyectoGD/pull/1).
- [Ejecución integral aprobada](https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46300906635): reconstrucción histórica, análisis, 24 pruebas unitarias y de integración, comprobación del tablero, prueba temporal, ejecución de notebooks y generación de entregables.
- Documentación técnica de las decisiones: `docs/cierre_fase1.md`,
  `docs/cierre_fase2.md` y `docs/cierre_faseC.md`.

La versión técnica validada corresponde al commit `440b4d5`. Las
actualizaciones administrativas posteriores de esta declaración y del enlace
al video no modifican los resultados de esa ejecución.
