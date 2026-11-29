"""Genera documentación de entrega a partir de artefactos recién verificados."""
from pathlib import Path
import json
from collections import Counter
from xml.sax.saxutils import escape
import duckdb
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, Image, PageBreak
from pypdf import PdfReader
from analisis_p1_p6 import cargar_nacional, nuevos, muertes, picos_chile
from metricas import cfr_pareada

R=Path("reports"); D=Path("docs")
def read(n): return json.loads((R/n).read_text(encoding="utf-8"))
def csv(n): return pd.read_csv(R/n)
def fmt(x,d=0):
    if pd.isna(x): return "s/d"
    return f"{x:,.{d}f}".replace(",","@").replace(".",",").replace("@",".")
def txt(x): return escape(str(x))
def md(x): return str(x).replace("|","\\|").replace("\n"," ")

DEFINICIONES={
"territorio_id":"Clave sustituta territorial; FK a dim_territorio.",
"fecha":"Fecha del reporte, no de actualización. En externas, fecha de observación.",
"report_date":"Fecha derivada del nombre del CSV.",
"archivo_origen":"Nombre del CSV fuente.","fila_origen":"Ordinal del registro (1 desde primera fila de datos).",
"sha256_origen":"Huella SHA-256 de los bytes originales.",
"errores_conversion":"Número de valores no nulos no convertibles en el registro.",
"detalle_conversion":"JSON con campo y valor original no convertible; NULL sin incidencias.",
"confirmed":"Casos acumulados notificados; NULL si ausentes o en cuarentena.",
"deaths":"Fallecidos acumulados notificados; NULL si ausentes o en cuarentena.",
"recovered":"Recuperados acumulados, cobertura discontinua.",
"active":"Activos publicados por JHU, no recalculados.",
"incident_rate":"Incidencia JHU por 100.000, no tasa propia.",
"case_fatality_ratio":"CFR publicada por JHU, porcentaje aparente.",
"clave_raw":"Clave territorial de la observación antes de consolidar.",
"territorio_key":"Etiqueta canónica de territorio.","uid":"Identificador UID JHU.",
"pais_iso3":"Dominio ISO3 analítico, incluye dependencias con ISO propio.",
"iso3":"Código de integración geográfica.","iso2":"Código territorial ISO2.",
"nivel":"Grano país, región/estado, condado o especial.",
"padre_id":"Padre observado del mismo dominio ISO; NULL si no resuelto.",
"estado_key":"Clave normalizada del estado/provincia para vincular hijos.",
"population":"Población territorial de referencia UID.","population_ref":"Referencia nacional UID.",
"poblacion":"Denominador nacional o territorial de referencia, no población dinámica.",
"lat":"Latitud decimal.","long":"Longitud decimal.","fips":"FIPS con ceros iniciales.",
"admin2":"Condado/municipio fuente.","province_state":"Provincia/estado fuente.",
"country_region":"País o entidad administradora publicada por JHU.",
"combined_key":"Clave combinada original de JHU.","last_update":"Marca temporal original; no usar como fecha del reporte.",
"etapa_esquema":"Uno de los cinco esquemas JHU detectados.",
"n_fuentes":"Número de observaciones de la clave lógica territorio-fecha.",
"conflicto":"Desacuerdo en casos o muertes; métricas principales en cuarentena.",
"conflicto_secundario":"Desacuerdo en métricas secundarias.",
"fecha_anterior":"Fecha de observación inmediatamente anterior.",
"dias_desde_anterior":"Distancia calendario desde la observación anterior.",
"delta_confirmed":"Diferencia firmada de casos entre observaciones.",
"delta_deaths":"Diferencia firmada de fallecidos entre observaciones.",
"new_confirmed":"Delta firmado sólo si las fechas son consecutivas.",
"new_deaths":"Delta firmado sólo si las fechas son consecutivas.",
"new_recovered":"Delta firmado de recuperados sólo entre fechas consecutivas.",
"retroceso_confirmed":"Acumulado de casos disminuye frente a observación anterior.",
"retroceso_deaths":"Acumulado de muertes disminuye frente a observación anterior.",
"granularidad":"Nacional informado o agregado subnacional sin duplicar padres.",
"incluido":"Observación incluida en roll-up por precedencia territorial.",
"conflictos_incluidos":"Número de hechos conflictivos incluidos.",
"multiples_nacionales":"Más de un subtotal nacional para ISO-fecha.",
"territorios_incluidos":"Número de territorios que aportan al agregado.",
"es_agregado":"Agregado OWID no territorial.",
"stringency_index":"Índice OxCGRT de medidas de jure, escala 0–100.",
"people_fully_vaccinated_per_hundred":"Personas con esquema completo por cien habitantes.",
"people_vaccinated_per_hundred":"Personas con al menos una dosis por cien habitantes.",
"match_uid":"Correspondencia no ambigua con tabla UID.",
}
def significado(c):
    if c in DEFINICIONES: return DEFINICIONES[c]
    if c.endswith("_anterior"): return "Valor acumulado de la observación anterior."
    if c.startswith("people_"): return "Métrica de vacunación publicada por OWID."
    if c.startswith("total_"): return "Total acumulado publicado por la fuente externa."
    if c in ("anio","mes","dia","trimestre","semana","dia_semana"): return "Atributo calendario derivado de fecha."
    return "Campo auxiliar de la fuente o derivación; tipo y nulos observados abajo."

def diccionario(h,q):
    l=["# Diccionario de datos — Sala de crisis COVID-19","",
       "Generado desde el DW de entrega. El grano de fact_covid es territorio × fecha; las tablas externas se cruzan por ISO3 × fecha. Los NULL se conservan; el cero es un valor observado. No confundir report_date con last_update.",
       "",f"Reportes: {h['origen']['archivos']}; observaciones: {h['origen']['filas']}; hechos: {h['hechos']}; territorios: {h['territorios']}.",
       "", "## Esquema, dominio y completitud"]
    with duckdb.connect("data/dw/covid.duckdb",read_only=True) as con:
        tablas=[("Capa limpia","read_parquet('data/clean/daily_reports.parquet')"),
                *[(t,t) for t in ("dim_fecha","dim_territorio","mapa_clave","fact_covid","observacion_mapa","grupos_observados","vacunacion","restricciones","v_nacional_acum","v_nacional_dia","v_balance_filas","v_linaje","v_incidencias_conversion","v_rollup_territorial")]]
        for title,rel in tablas:
            cols=con.execute("DESCRIBE SELECT * FROM "+rel).fetchall()
            names=[c[0] for c in cols]
            quoted=['"'+c.replace('"','""')+'"' for c in names]
            vals=con.execute("SELECT count(*),"+",".join("count(*)-count("+c+")" for c in quoted)+" FROM "+rel).fetchone()
            l += ["",f"### {title}",f"Filas: {vals[0]:,}.","","| Campo | Tipo observado | Nulos | Significado |","|---|---|---:|---|"]
            for c,n in zip(cols,vals[1:]): l.append(f"| `{c[0]}` | {md(c[1])} | {n:,} | {significado(c[0])} |")
    l += ["","## Reglas ejecutadas (seis dimensiones)","","| Regla | Dimensión | Umbral | Resultado | Estado | Decisión |","|---|---|---|---|---|---|"]
    for r in q["reglas"]: l.append("| "+" | ".join(md(r.get(k,"")) for k in ("nombre","dimension","umbral","valor","estado","decision"))+" |")
    l += ["","## Linaje y decisiones","Archivo → ordinal y SHA-256 → clave raw → mapa_clave → territorio_id + fecha → fact_covid → vistas → análisis y tablero. v_linaje conserva alternativas; v_balance_filas contabiliza grupos; v_incidencias_conversion conserva los valores rechazados. Una cuarentena no elimina la clave lógica. Los padres tienen precedencia sobre hijos para agregaciones.","",
          "Índice: penalizaciones 30/20/20/15/15 por retrocesos, brechas, deaths>confirmed, negativos y CFR>100; saturación relativa al 5%, 5%, 1%, 0,1% y 1%. Heurístico. Ver docs/cierre_fase1.md y docs/cierre_fase2.md.",
          "", "## Publicación y límites","Regla R6: supresión obligatoria para población pequeña (<5.000) o desconocida. Conteos 1–4 como <5; serie, tasas y pronósticos reservados. Complementaria en Chile según Unknown. No publicar el DW analítico en un sitio público. Fuentes JHU, OWID, OxCGRT; datos agregados. Ver docs/cierre_faseC.md."]
    (D/"diccionario_datos.md").write_text("\n".join(l)+"\n",encoding="utf-8")

styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name="TituloGD",fontName="Helvetica-Bold",fontSize=24,leading=28,textColor=colors.HexColor("#19384d"),spaceAfter=15))
styles.add(ParagraphStyle(name="SeccionGD",fontName="Helvetica-Bold",fontSize=16,leading=20,textColor=colors.HexColor("#19384d"),spaceAfter=10))
styles.add(ParagraphStyle(name="TextoGD",fontName="Helvetica",fontSize=10,leading=14,spaceAfter=8,textColor=colors.HexColor("#263742")))
styles.add(ParagraphStyle(name="CeldaGD",fontName="Helvetica",fontSize=8.5,leading=11))
def p(s,style="TextoGD"): return Paragraph(txt(s),styles[style])
def table(rows,widths):
    t=Table([[p(v,"CeldaGD") for v in row] for row in rows],colWidths=widths,repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#dbe8ee")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f3f6f7")]),("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),5)]))
    return t
def fig(n,w=480,h=245):
    im=Image(str(R/n));k=min(w/im.imageWidth,h/im.imageHeight);im.drawWidth=im.imageWidth*k;im.drawHeight=im.imageHeight*k;return im
def footer(c,doc):
    c.setStrokeColor(colors.HexColor("#d0dce2"));c.line(44,42,A4[0]-44,42)
    c.setFont("Helvetica",8);c.setFillColor(colors.HexColor("#435967"));c.drawString(44,28,"IN1232C | Gestion de Datos | Sala de crisis COVID-19");c.drawRightString(A4[0]-44,28,str(doc.page))
def pdf(name,story,maxpages):
    path=D/name
    SimpleDocTemplate(str(path),pagesize=A4,rightMargin=44,leftMargin=44,topMargin=44,bottomMargin=55,title=name).build(story,onFirstPage=footer,onLaterPages=footer)
    n=len(PdfReader(path).pages);assert 1<=n<=maxpages,(name,n)
    print(name,n,"páginas")
def page(story,title,items):
    if story: story.append(PageBreak())
    story.append(p(title,"SeccionGD"));story.extend(items)
def main():
    h=read("validacion_fase1.json");q=read("calidad_reglas.json");a=read("validacion_fase2.json")
    b=read("benchmark.json");demo=read("demo_video.json");bio_demo=read("demo_video_biobio.json")
    p1=csv("p1_cierre_paises.csv");chl=p1[p1.pais_iso3.eq("CHL")].iloc[0]
    reg=csv("p2_regiones.csv");bio=reg[reg.region.eq("Biobio, Chile")].iloc[0]
    scores=csv("p5_siluetas.csv");groups=csv("p5_grupos.csv");asig=csv("p5_asignaciones.csv");bt=csv("p6_backtest.csv")
    ev=read("p6_alertas.json");p7=read("p7_vacunacion.json");ch7=next(x for x in p7 if x["pais"]=="CHL")
    df=cargar_nacional();cc,dd=nuevos(df,"CHL"),muertes(df,"CHL")
    pre=cfr_pareada(cc.loc[:"2021-01-31"],dd.loc[:"2021-01-31"])
    post=cfr_pareada(cc.loc["2021-06-01":],dd.loc["2021-06-01":])
    c=Counter(r["estado"] for r in q["reglas"]);ext=h["cobertura_externa"]
    diccionario(h,q)
    recs=[
      ("1. Estándar de calidad antes de publicar","Unidad de epidemiología y gobierno de datos","Calendario completo; cero duplicados estructurales; porcentaje de conflictos resueltos con linaje.","Los conflictos y faltantes no son ceros. Establecer revisión diaria y auditoría de correcciones."),
      ("2. Alerta como disparador de revisión, no decisión automática","Vigilancia epidemiológica","Sensibilidad a 28/42 días, falsas alarmas, cobertura y MAE por corte; validación prospectiva.","Una alerta de crecimiento no identifica una variante. Revisar capacidad hospitalaria y testeo antes de intervenir."),
      ("3. Seguimiento regional con protección y contexto","SEREMI y equipo de datos","Cobertura regional, tasas por 100.000 válidas y cero celdas protegidas exactas en tablero.","Priorizar regiones por evidencia comparable, incorporar vacunación y restricciones como contexto no causal.")
    ]
    st=[p("Informe técnico","TituloGD"),p("Sala de crisis COVID-19 | Entrega 02-12-2026"),p("Plataforma reproducible de datos históricos JHU, análisis P1–P7 y tablero Streamlit."),
        table([["Reportes","Observaciones","Hechos","Territorios"],[fmt(h["origen"]["archivos"]),fmt(h["origen"]["filas"]),fmt(h["hechos"]),fmt(h["territorios"])]],[110,130,130,130]),
        Spacer(1,12),p("Resumen: calendario completo, cinco esquemas, cero ambigüedades nacionales. El DW separa observación de hecho y conserva conflictos. Los resultados son descriptivos y retrospectivos."),
        p("Fuentes: Johns Hopkins CSSE, Our World in Data (vacunación) y OxCGRT. Repositorio: BeatrizVidalA/ProyectoGD, rama cierre-hito3."),p("El informe ejecutivo complementario contiene tres recomendaciones. El video sustituye la defensa presencial. Las contribuciones efectivas se declaran en contribuciones.md.")]
    page(st,"1. Arquitectura, ingesta y motor",[p("Raw: CSV originales y manifiestos SHA-256 por archivo; calendario 22-01-2020 a 09-03-2023. Clean: cinco esquemas homologados en Parquet tipado, archivo/fila/hash y valores inválidos registrados. DW: DuckDB local, grano territorio × fecha; publicación atómica sólo tras controles."),
      table([["Formato","Tamaño MB","Lectura s"],["CSV",fmt(b["csv_bytes"]/1e6,1),fmt(b["csv_seg"],2)],["Parquet",fmt(b["parquet_bytes"]/1e6,1),fmt(b["parquet_seg"],2)]],[190,150,150]),p(b["metodo"]),p("DuckDB permite OLAP SQL columnar sobre Parquet sin servidor; SQLite es útil para OLTP local pero orientado a filas, PostgreSQL ofrece concurrencia y administración centralizada, a cambio de instalar y operar un servidor. Spark sería excesivo para esta escala local."),
      p("Equivalente nube: almacenamiento de objetos para raw/clean, catálogo y consulta serverless (por ejemplo S3 + Athena), orquestación programada y dashboard. Estimación de escenario, no tarifa verificada: 5 GB almacenados × USD 0,03/GB-mes + 100 GB consultados × USD 0,005/GB ≈ USD 0,65/mes sólo almacenamiento y escaneo; sumar cómputo, tráfico, monitoreo y BI. Costos dependen de región y uso; sin contratación de servicios.")])
    page(st,"2. Modelo dimensional y calidad",[p("dim_fecha y dim_territorio relacionan fact_covid por claves. mapa_clave traduce nombres históricos; UID identifica dominios ISO y padres. vacunacion y restricciones se integran por ISO3-fecha, sin multiplicar hechos. v_nacional_acum y v_nacional_dia evitan sumar un subtotal con sus hijos."),
      table([["Origen","Claves","Filas originales","Hechos"]]+[[x["tratamiento"],fmt(x["claves"]),fmt(x["filas_origen"]),fmt(x["hechos"])] for x in h["balance"]],[180,90,120,110]),
      p(f"Dominios ISO: {ext['paises']}; OWID: {ext['owid']}; OxCGRT: {ext['oxcgrt']}. Sin denominador: {h['paises_dia_sin_denominador']} país-día. No confundir dominios con Estados soberanos."),
      p(f"Reglas: {c['ok']} OK, {c['warn']} advertencias, {c['fail']} fallos de calidad histórica. Los controles estructurales independientes pasan; una anomalía histórica no se corrige inventando datos."),
      p("Completitud, unicidad, validez, consistencia, exactitud y oportunidad: detalle de reglas, umbrales, resultados y nulos en diccionario_datos.md. Linaje: archivo → fila → clave_raw → territorio_id/fecha → vistas. Deltas firmados; nuevos diarios sólo si días consecutivos. Los conflictos se aíslan, no se eliminan.")]
    )
    page(st,"3. P1 — Chile frente a Sudamérica",[p(f"Chile: {fmt(chl.casos)} casos y {fmt(chl.fallecidos)} fallecidos; {fmt(chl.casos_100k)} y {fmt(chl.fallecidos_100k,1)} por 100.000. Última fila al corte; las tasas no representan todas las infecciones. Picos MA7 calculados: "+", ".join(picos_chile(df))+"."),fig("fig_p1_suramerica.png",480,250),fig("fig_p1_chile_olas.png",480,250)])
    page(st,"4. P2 y P3 — Regiones y letalidad aparente",[p(f"Biobío: {fmt(bio.fallecidos_100k,1)} fallecidos/100.000, puesto {int(reg.index[reg.region.eq('Biobio, Chile')][0])+1} de {len(reg)}. Cambio neto entre 31-05-2020 y 09-03-2023; incluye correcciones firmadas. Unknown no participa del ranking."),fig("fig_p2_regiones.png",480,235),p(f"CFR chilena: {fmt(pre,2)}% hasta enero 2021 y {fmt(post,2)}% desde junio 2021. Días pareados válidos. Testeo, rezago, variantes y vacunación pueden influir; no inferir letalidad individual ni causalidad."),fig("fig_p3_letalidad.png",480,230)])
    worst=csv("calidad_pais.csv").nsmallest(10,"indice")
    page(st,"5. P4 y P5 — Calidad y segmentación",[p("Índice heurístico 0–100: penalizaciones relativas por retrocesos, gaps, fallecidos>casos, negativos y CFR>100. No es una medida clínica de exactitud."),table([["ISO","Índice","Retrocesos","Brechas >7d"]]+[[x.pais_iso3,fmt(x.indice,1),fmt(x.retrocesos),fmt(x.gaps_largos)] for _,x in worst.iterrows()],[100,120,140,140]),
      p(f"KMeans de curvas semanales normalizadas: {a['p5_paises']} países, k={a['p5_k']}, silueta {fmt(scores.silueta.max(),3)}; separación débil. Semilla 42, n_init=10; ARI al repetir = {a['p5_repetibilidad_ari']}. Cohorte >=100.000 casos, cobertura >=65%, semanas comunes >=80%, mediana residual sólo para clustering."),fig("fig_p5_clusters.png",450,220)])
    page(st,"6. P6 — Pronóstico y alerta",[p("Promedio MA7 y Holt amortiguado, horizonte 14. Entrenamiento hasta corte inclusive, imputación limitada dentro del entrenamiento; realidad observada sin imputar. MAPE con piso 1 es sensible a ceros; se reporta también WMAPE y MAPE positivos en CSV."),
      table([["Corte","Días","MAE base","MAE Holt","WMAPE Holt"]]+[[r.corte,fmt(r.evaluables),fmt(r.base_mae,1),fmt(r.holt_mae,1),fmt(r.holt_wmape,1)+"%"] for _,r in bt.iterrows()],[110,55,110,110,115]),
      fig("fig_p6_pronostico.png",480,200),
      table([["Ventana","Picos asociados","Falsas","Alzas menores","Censuradas"]]+[[e["ventana"],sum(x["activaciones"]>0 for x in e["olas"].values()),len(e["falsas_alarmas"]),len(e["alzas_menores_sin_ola_mayor"]),len(e["censuradas"])] for e in ev],[90,110,90,110,100]),
      p("Alerta: variación MA7 >=30% e incidencia >=6/100.000/día. Picos asociados retrospectivamente; no identifica variantes ni predice febrero con un corte de diciembre.")])
    page(st,"7. P7 — Vacunación y fuentes externas",[p("Mortalidad semanal sólo con siete días válidos. Cobertura OWID conocida al domingo (caduca a 28 días), sin bfill ni ceros inventados. Spearman por rezago 0–8; no causalidad, sin p-valores que supongan independencia temporal."),
      table([["ISO","Antes 50%","Después 50%","Rho a 8 sem.","Pares"]]+[[x["pais"],fmt(x["fallecidos_100k_sem_antes_50pct"],2),fmt(x["fallecidos_100k_sem_despues_50pct"],2),fmt(x["spearman_por_lag"][-1][1],3),x["spearman_por_lag"][-1][2]] for x in p7],[60,110,110,110,110]),
      p("Unidades antes/después: fallecidos semanales por 100.000, sólo semanas con cobertura observada."),fig("fig_p7_vacunacion.png",480,245),p("OxCGRT: medidas de jure y notificaciones JHU. La política puede responder a la curva, no al revés únicamente. Límites de cobertura y resultados en hallazgos_restricciones.md.")])
    page(st,"8. Protección, tablero y reproducibilidad",[p("Datos agregados, sin microdatos personales. Ley 19.628 vigente; Ley 21.719 de vigencia diferida al 15-10-2027 (Ley 21.855). R6 es una política académica, no umbral legal universal. La interfaz reserva territorios pequeños/desconocidos, etiqueta <5 y oculta derivados, incluidas alertas. Reserva complementaria para Unknown Chile cuando corresponde."),
      p("Streamlit: país o región, inicio de tendencia y corte, indicadores, mapa mundial y regional, tablas, alerta, pronóstico comparado y calidad al corte. Pruebas AppTest y Chromium sobre datos históricos. No publicar el DW analítico en un sitio web."),
      p(f"Demostración Chile y Biobío, 15-01-2022: alerta {demo['alerta']['estado']} / {bio_demo['alerta']['estado']}; MAE Holt {fmt(demo['holt']['mae'],2)} / {fmt(bio_demo['holt']['mae'],2)}. Se alteraron {demo['no_fuga']['filas_futuras_modificadas']} y {bio_demo['no_fuga']['filas_futuras_modificadas']} filas futuras en copias temporales: pronóstico y alerta idénticos. Catálogo de correcciones y umbrales retrospectivos; no certificación prospectiva."),
      p("Reproducir con Python 3.11, requirements.txt, comandos README y pruebas. El paquete incluye clean y DW, no raw. Fuentes: github.com/CSSEGISandData/COVID-19; github.com/owid/covid-19-data; github.com/OxCGRT/covid-policy-dataset; bcn.cl/leychile. Ver documentos de cierre A/B/C y evidencia JSON.")])
    pdf("informe_tecnico.pdf",st,15)
    co=[p("Informe al Comité","TituloGD"),p("Sala de crisis COVID-19 | Evidencia para la próxima pandemia"),table([["Casos Chile","Fallecidos Chile","Casos/100k","Muertes/100k"],[fmt(chl.casos),fmt(chl.fallecidos),fmt(chl.casos_100k),fmt(chl.fallecidos_100k,1)]],[125]*4),
      Spacer(1,10),p("Hallazgos","SeccionGD"),p(f"Chile ocupa el segundo lugar sudamericano en casos y fallecidos por 100.000 en el corte histórico. Biobío registra {fmt(bio.fallecidos_100k,1)} fallecidos por 100.000 desde junio de 2020, puesto 10 de 16. La CFR aparente pasa de {fmt(pre,2)}% a {fmt(post,2)}% en los períodos comparados; no prueba efecto causal."),
      p(f"La segmentación de {a['p5_paises']} países muestra dos grupos de curvas, con separación débil (silueta {fmt(scores.silueta.max(),3)}). El pronóstico de enero 2022 anticipa crecimiento, pero subestima magnitud. La alerta es señal para revisión, no certeza."),
      p(f"En Chile, las semanas observadas bajo 50% de vacunación registran {fmt(ch7['fallecidos_100k_sem_antes_50pct'],2)} fallecidos/100.000, y sobre el umbral {fmt(ch7['fallecidos_100k_sem_despues_50pct'],2)}. Comparación ecológica descriptiva."),
      fig("fig_p1_chile_olas.png",480,220),p("Los datos son notificaciones históricas: dependen de testeo, registros, población de referencia y correcciones. No son vigilancia actual.")]
    page(co,"Tres recomendaciones operativas",[item for r in recs for item in [p(r[0],"SeccionGD"),p(r[3]),p("Responsable propuesto: "+r[1]),p("Indicador: "+r[2]),Spacer(1,5)]]+[p("Fuente: JHU, OWID y OxCGRT; período 22-01-2020 a 09-03-2023. Resultados retrospectivos. El informe técnico y el tablero documentan metodología, calidad y protección.")])
    pdf("informe_comite.pdf",co,2)

if __name__=="__main__": main()
