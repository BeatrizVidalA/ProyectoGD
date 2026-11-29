# Guion del video — Sala de crisis COVID-19

**Duración objetivo: 9:40 (máximo 10:00).** Entrega: 02-12-2026, 23:59.
Los cuatro integrantes intervienen; los turnos son una propuesta de grabación,
no una asignación de autoría. Ajustar palabras a la voz de cada participante.
Grabar pantalla y voz mostrando el sistema real, no sólo capturas.
Los números abajo corresponden a la ejecución integral aprobada 46296124565;
contrastarlos con los informes regenerados del paquete final.

## Preparación

- Abrir informe técnico, informe al Comité, notebook Hito 3 y terminal en la raíz.
- Abrir el dashboard con `python -m streamlit run dashboard/app.py`.
- Comprobar conexión de red para el mapa base Plotly; evitar notificaciones.
- Usar Chile 15-01-2022 como caso de demostración; Biobío como filtro alternativo.
- Grabar en MP4, revisar audio y duración, cargar como YouTube oculto o Drive
  con acceso abierto. Probar enlace desde ventana privada. Pegar en README y EVA.

## 0:00–2:00 | Integrante 1 — Arquitectura y calidad

**Pantalla:** Hito 2, esquema DW, balance y diccionario.

“Construimos una plataforma histórica de COVID-19 con 1.143 reportes diarios
de Johns Hopkins, desde el 22 de enero de 2020 hasta el 9 de marzo de 2023.
La arquitectura tiene tres capas. En raw conservamos las fuentes y sus huellas
de integridad. En clean homologamos los cinco esquemas y guardamos Parquet,
con archivo, fila y hash para trazar cada observación. En DuckDB construimos
un modelo estrella con hechos por territorio y fecha, dimensiones calendario
y territorio, y fuentes externas OWID y OxCGRT enlazadas por ISO3 y fecha.

Procesamos 4.287.473 observaciones. El balance permite explicar la diferencia
con los hechos del DW: los registros coherentes se consolidan, las métricas
contradictorias quedan en cuarentena y se conserva su linaje. No inventamos
ceros donde no hay datos. Tampoco contamos simultáneamente un total nacional
y sus regiones. El diccionario registra tipos, nulos, reglas y decisiones.
Las pruebas automatizadas bloquean errores estructurales antes de publicar.”

## 2:00–4:20 | Integrante 2 — P1 a P7, resultados

**Pantalla:** gráficos e informe, alternar P1/P2/P3/P5/P6/P7.

“P1 compara los doce países soberanos de Sudamérica: Chile termina segundo
en casos y fallecidos por cien mil, con 27.162 y 336,2 respectivamente.
P2 compara las regiones desde junio de 2020 usando cambios netos del acumulado;
Biobío ocupa el décimo puesto de dieciséis, con 309,2 fallecidos por cien mil.
P3 muestra una disminución de la CFR aparente de 2,49% a 0,62% entre los períodos
comparados. No demuestra causalidad: influyen testeo, variantes y registro.
P4 usa un índice heurístico de calidad con penalizaciones relativas; no es
una certificación clínica del dato.
P5 agrupa curvas semanales normalizadas: 132 países, dos grupos y silueta
0,183. La separación es débil; repetimos el ajuste y obtuvimos las mismas
asignaciones. P6 compara un modelo base MA7 con Holt amortiguado en cinco cortes.
La alerta usa crecimiento e incidencia; su evaluación es retrospectiva y
depende de la ventana. No significa haber predicho una variante.
P7 relaciona cobertura de vacunación con mortalidad semanal posterior.
En Chile observamos 3,28 fallecidos por cien mil bajo 50% de cobertura frente
a 1,26 sobre el umbral, sólo semanas con datos válidos. Es una asociación
ecológica, no una estimación causal.”

## 4:20–6:40 | Integrante 3 — Dashboard en vivo

**Pantalla:** navegador; hacer clic en filtros y pestañas.

“Este es el tablero real. Seleccionamos Chile y el 9 de marzo de 2023.
Los KPIs muestran el acumulado y tasas de referencia; el mapa mundial usa
la última observación al corte. En el mapa regional observamos las regiones
de Chile. Cambiamos a Biobío y al 15 de enero de 2022 para ver la tendencia.
Si seleccionamos una fecha anterior a los reportes regionales, el sistema
advierte que no hay datos en vez de mostrar cero.

La pestaña Calidad calcula conflictos, retrocesos y faltantes al corte.
La supresión es obligatoria, no hay botón para desactivarla. Seleccionemos
un dominio con población pequeña/desconocida: el tablero reserva la serie
y los derivados; si corresponde, la etiqueta es menor que cinco.
Los puntos neutros no representan magnitudes ocultas. Estas medidas
reducen divulgación, pero no garantizan anonimato frente a fuentes externas.”

**Acciones concretas:** Chile al cierre → mapa mundial → mapa de Chile →
Biobío al 15-01-2022 → Calidad → elegir territorio pequeño → restaurar CHL.

## 6:40–9:10 | Integrante 4 — Código y pronóstico

**Pantalla:** pestaña Pronóstico y alerta, después terminal.

“Elegimos Chile al 15 de enero de 2022. La alerta está activa:
crecimiento semanal 144,9%, incidencia 31,15 por cien mil al día, sobre
los umbrales 30% y 6. El modelo sólo usa observaciones hasta el corte.
La comparación usa los 14 días siguientes exclusivamente para evaluación.”

Ejecutar en terminal, no mostrar únicamente una salida guardada:

```powershell
python src/demo_video.py --territorio CHL --fecha-corte 2022-01-15
```

“Esta ejecución invoca alerta y pronosticar con horizonte 14, presenta la
comparación por fecha y calcula los errores. Holt obtiene MAE de 8.257,90
casos diarios frente a 11.224,50 de la base. Aunque mejora la base, ambos
subestiman el crecimiento. No se ocultan esos errores.
Para comprobar fuga temporal, el script crea un DW temporal y altera
418 registros posteriores al corte. Repite las funciones y verifica que
pronóstico y alerta sean idénticos. La base original no se modifica.
Esto comprueba el corte en este caso, no garantiza un sistema prospectivo.”

## 9:10–9:40 | Cierre (integrante 4 o frase breve de cada uno)

“Proponemos controlar calidad y linaje antes de publicar, utilizar alertas
como señal de revisión humana y monitorear regiones con tasas comparables
y protección de datos. Entregamos código, datos limpios, DW, notebooks,
informes y pruebas reproducibles. Gracias.”

## Checklist previo a EVA

- [ ] Los cuatro aparecen o intervienen con voz y explican una parte.
- [ ] Duración <=10:00 y MP4 reproducible.
- [ ] Mostrar los dos mapas, filtros, supresión, advertencias, alerta y terminal.
- [ ] Confirmar nombres y aportes reales en contribuciones.md.
- [ ] Añadir enlace accesible a README.md y comentario EVA.
- [ ] Entregar el ZIP final actualizado con README que contiene enlace.
