# Sala de crisis COVID-19 — Gestión de Datos IN1232C

Proyecto semestral 2026-2. Plataforma histórica JHU, análisis P1–P7, calidad, modelo dimensional y tablero. Rama de cierre: `cierre-hito3`. Entrega: **2 de diciembre de 2026, 23:59**.

## Entrega y video

**Enlace al video:** PENDIENTE DE GRABACIÓN (equipo: reemplazar este texto por el enlace accesible y pegarlo en EVA). MP4, máximo 10 minutos, participación de los cuatro integrantes. Ver [guion](docs/guion_video.md).

El paquete ZIP generado por la ejecución de cierre incluye Parquet limpio, DW, código, notebooks ejecutados, informes PDF, diccionario, gráficos, pruebas y manifiesto. No incluye raw, .git ni entorno virtual. Descargar el artefacto de entrega de la [ejecución de GitHub Actions](https://github.com/BeatrizVidalA/ProyectoGD/actions) que termine correctamente. Los PDF, notebooks y resultados generados dentro del ZIP son los definitivos de esa ejecución; las copias antiguas versionadas en Git no se deben entregar. Verificar SHA-256 e inventario. Completar nombres/aportes y enlace de video antes de EVA.

## Ejecutar el paquete ya construido

Descomprimir; abrir terminal en la carpeta que contiene README. Python 3.11 (entorno validado en Linux); Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

En Linux/macOS: `python3.11 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `.venv/bin/python -m streamlit run dashboard/app.py`.
Abrir http://localhost:8501. No hace falta descargar raw para usar el DW incluido.
Para verificarlo (usar el Python del entorno):
```bash
python src/validar_dw.py
python -m unittest discover -s tests -v
python src/demo_video.py --territorio CHL --fecha-corte 2022-01-15
```

## Reconstrucción completa desde fuentes

Desde raíz, con el entorno activado:
```bash
python src/descargar_reportes.py
python src/ingesta.py --sin-medicion
python src/territorios.py
python src/construir_dw.py
python src/calidad.py
python src/verificar_historico.py
python src/consultas_olap.py
python src/analisis_p1_p6.py
python src/p7_vacunacion.py
python src/analisis_restricciones.py
python src/verificar_analisis.py
python src/benchmark_entrega.py
python src/demo_video.py --salida reports/demo_video.json
python src/demo_video.py --territorio "Biobio, Chile" --salida reports/demo_video_biobio.json
python src/generar_entregables.py
```
La reconstrucción requiere red y espacio para raw. `--sin-medicion` omite sólo el benchmark antiguo; benchmark_entrega mide el corpus real. Los notebooks muestran resultados del mismo pipeline; ejecutar con Jupyter o nbclient. GitHub Actions realiza la construcción, las pruebas, la generación y el empaquetado. No reutilizar archivos de un DW anterior al cierre.

## Video y tablero

Seleccionar Chile, corte 15-01-2022. Pestañas Situación, Mapa mundial, Mapa de Chile, Pronóstico y alerta, Calidad. Probar Biobío y fecha anterior a reportes regionales. La supresión obligatoria protege conteos pequeños y derivados; no es desactivable. Mostrar la ejecución de `src/demo_video.py`: invoca ambas funciones y altera sólo datos futuros de un DW temporal para probar invariancia.

## Estructura

- `src/`: ingesta, territorios, DW, calidad, OLAP, análisis, modelos, publicación y scripts de validación/generación.
- `data/clean/`: Parquet; `data/dw/`: DuckDB (incluidos en paquete, excluidos de Git).
- `notebooks/`: Hito 1, 2 y 3; compilación de notebooks ejecutados.
- `dashboard/app.py`: Streamlit.
- `docs/`: diccionario y PDFs generados; guion y documentación del cierre.
- `reports/`: evidencia cuantitativa, figuras, capturas y resultados de pruebas.
- `tests/`: pruebas unitarias y de integración.
- `contribuciones.md`: confirmar aportes del equipo y declarar asistencia de IA.

## Fuentes y límites

[JHU CSSE](https://github.com/CSSEGISandData/COVID-19) (1.143 reportes, cinco esquemas, series y UID); [OWID](https://github.com/owid/covid-19-data) (vacunación); [OxCGRT](https://github.com/OxCGRT/covid-policy-dataset) (restricciones). Dominios ISO no equivalen a Estados soberanos. Las tasas usan población de referencia; datos agregados históricos, asociaciones no causales. Alertas retrospectivas, no sistema clínico. Consultar [fase A](docs/cierre_fase1.md), [fase B](docs/cierre_fase2.md) y [fase C](docs/cierre_faseC.md).

El video reemplaza la presentación presencial. **No fusionar ramas sin aprobación del equipo.**
