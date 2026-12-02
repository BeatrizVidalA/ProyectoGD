# Fase C — Producto, protección y demostración

La aceptación histórica de la fase A/B del commit 288509a terminó correctamente:
https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46294315698

- 4.287.473 observaciones, 1.143 archivos y cinco esquemas; 80 grupos en cuarentena.
- Cero combinaciones con varios nacionales; 236 dominios ISO, cruces OWID 216 y OxCGRT 184.
- P1–P7 recalculados, 132 países en KMeans (ARI=1), cinco cortes y demostración 14/14 días.
- Primera aceptación de interfaz: 22 pruebas unitarias y dos AppTest reales, servidor saludable:
  https://github.com/BeatrizVidalA/ProyectoGD/actions/runs/46295705493

## T14: protección de datos
Regla académica R6: para población <5.000 o desconocida, conteos 1–4 se muestran
como <5, sin número exacto. Se reserva toda la serie numérica, incluso otros
conteos, para evitar reconstrucción mediante diferencias temporales. No se
exponen derivados, tasas, tamaños/color de burbujas, pronósticos, errores ni
alertas del territorio protegido. No existe interruptor de desactivación.
Las tablas públicas sólo contienen etiquetas seguras; los gráficos reciben
valores ya enmascarados. Si Unknown, Chile contiene celdas sensibles, Aysén se
reserva como complemento fijo, evitando reconstrucción mediante resta del total
nacional y las otras regiones. No implica anonimato frente a fuentes externas.
El DW de investigación queda intacto; no publicarlo como parte de un sitio web.
Marco chileno: Ley 19.628; Ley 21.719 de vigencia diferida, actualmente prevista
para el 15-10-2027 por Ley 21.855 (publicada 23-11-2026):
https://www.bcn.cl/leychile/navegar?idNorma=1230520 .
Los umbrales R6 son académicos, no se atribuyen a un mandato legal universal.

## T15: tablero
Desde la raíz del repositorio, ejecutar:
```bash
python -m streamlit run dashboard/app.py
```
Filtros: fecha de corte (incluida), inicio de tendencia, país/16 regiones de Chile.
Mapas mundial y regional: última observación hasta corte, tasas, fecha de
observación y puntos neutros sin magnitud para reservas/nulos. El mapa regional
no incluye Unknown. Tablas no dependen de la disponibilidad de coordenadas.
Antes del 20-05-2020 se indica que no existen datos regionales.
Los contadores de calidad se calculan al corte, no se reutilizan cifras antiguas.

## T16: caso para la grabación
Seleccionar Chile y fecha 15-01-2022. El panel de desafío muestra alerta,
predicción base y Holt, 14 días posteriores, observaciones alineadas por fecha
y métricas. Luego ejecutar en terminal:
```bash
python src/demo_video.py --territorio CHL --fecha-corte 2022-01-15
python src/demo_video.py --territorio "Biobio, Chile" --fecha-corte 2022-01-15
```
El script llama explícitamente a alerta() y pronosticar(...,14), compara
pronóstico y realidad, genera JSON y realiza una prueba de invariancia: copia
sólo la serie territorial a una base temporal, modifica los acumulados futuros
y comprueba que ni pronóstico ni alerta cambien. El DW original no se modifica.
Es una comprobación retrospectiva de corte temporal; no certifica un modelo
prospectivo. Las correcciones catalogadas y umbrales se definieron retrospectivamente.

## T17: pruebas
```bash
python -m unittest discover -s tests -v
python tests/test_dashboard_real.py -v
```
Las pruebas AppTest requieren el DW histórico. El workflow histórico reconstruye,
verifica P1–P7, ejecuta AppTest, la prueba real de no fuga y abre Streamlit en
Chromium para verificar renderizado de marcadores y capturas. La evidencia queda
en el artefacto evidencia-integral. Las pruebas unitarias sin DW omiten las dos
pruebas de integración, que se ejecutan separadamente con el DW. Consultar
resultados del commit exacto; el documento no afirma éxito antes de observar logs.

## Pendientes de cierre D
Regenerar informes, diccionario y notebook ejecutado, empaquetar datos limpios
y DW, declarar contribuciones efectivas, añadir enlace al video en README y EVA.
No fusionar ramas antes de aprobación. El video (máx. 10 min) exige participación
de todos los integrantes y debe mostrar el sistema real.
