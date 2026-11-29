"""R4/R5 — Análisis P1–P6: calcula todos los números y genera los gráficos.

    python src/analisis_p1_p6.py

Salidas:

- `reports/hallazgos_p1_p6.md` — todas las cifras, citables en los informes.
- `reports/fig_*.png`          — gráficos para informes y tablero.

Decisiones:

- Tasas por 100.000 habitantes con la población de referencia JHU
  (nacional si hubo fila nacional; si no, suma de subnacionales).
- Media móvil de 7 días (MA7) para tendencias.
- Los días de corrección masiva (ver `modelos.DIAS_CORRECCION*`) se excluyen
  del numerador y denominador de la CFR y de los promedios cuando envenenan
  el cálculo; las cifras acumuladas los conservan y quedan marcadas.
- Chile se analiza a nivel nacional antes del 2020-05-20 y por regiones
  después; el `Unknown, Chile` se reporta aparte y no entra en rankings.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from modelos import backtest, evaluar_alerta, comparar_pronostico
from metricas import diario, ma7, cierre, cfr_pareada

DW = Path("data/dw/covid.duckdb")
REPORTES = Path("reports")
NO_TASAS = {"ATA", "MAF"}
SURAMERICA = ["CHL", "ARG", "PER", "COL", "BRA", "ECU", "URY", "PRY", "BOL", "VEN", "GUY", "SUR"]
NOMBRES = {"CHL": "Chile", "ARG": "Argentina", "PER": "Perú", "COL": "Colombia",
           "BRA": "Brasil", "ECU": "Ecuador", "URY": "Uruguay", "PRY": "Paraguay",
           "BOL": "Bolivia", "VEN": "Venezuela", "GUY":"Guyana", "SUR":"Surinam"}


def cargar_nacional() -> pd.DataFrame:
    con = duckdb.connect(str(DW), read_only=True)
    df = con.execute("""
        SELECT pais_iso3, fecha, confirmed, deaths, poblacion, granularidad
        FROM v_nacional_dia
        WHERE pais_iso3 IS NOT NULL
        ORDER BY pais_iso3, fecha
    """).df()
    con.close()
    df["fecha"] = pd.to_datetime(df["fecha"])
    return df.set_index(["pais_iso3", "fecha"]).sort_index()


def nuevos(df, pais):
    return diario(df.loc[pais], pais, "confirmed")


def muertes(df, pais):
    return diario(df.loc[pais], pais, "deaths")


def picos_chile(df):
    from scipy.signal import find_peaks
    m = ma7(nuevos(df,"CHL"))
    p, _ = find_peaks(m.values, distance=120, prominence=500)
    return [str(m.index[i].date()) for i in p]


def fig_guardada(nombre: str) -> Path:
    ruta = REPORTES / nombre
    plt.tight_layout()
    plt.savefig(ruta, dpi=150)
    plt.close()
    return ruta


def p1(df: pd.DataFrame, hallazgos: list[str]) -> None:
    acum = df.reset_index().sort_values("fecha").groupby("pais_iso3").tail(1).set_index("pais_iso3")
    acum = acum.rename(columns={"confirmed":"casos","deaths":"fallecidos"})
    acum = acum.loc[acum.poblacion.gt(0)]
    acum.to_csv(REPORTES / "p1_cierre_paises.csv")
    acum["casos_100k"] = (1e5 * acum["casos"] / acum["poblacion"]).round(0)
    acum["fallecidos_100k"] = (1e5 * acum["fallecidos"] / acum["poblacion"]).round(1)

    hallazgos.append("## P1 — Chile vs Sudamérica\n")
    hallazgos.append("| País | Última fecha | Casos/100.000 | Fallecidos/100.000 |")
    hallazgos.append("|---|---|---|---|")
    for pais in acum.reindex(SURAMERICA).sort_values("casos_100k",ascending=False).index:
        a = acum.reindex(SURAMERICA).loc[pais]
        hallazgos.append(f"| {NOMBRES[pais]} | {str(a['fecha'])[:10]} | {a['casos_100k']:,.0f} | {a['fallecidos_100k']:.1f} |")
    hallazgos.append("")

    chl_n = nuevos(df, "CHL")
    chl_ma7 = ma7(chl_n)
    picos = [chl_ma7.index.get_loc(pd.Timestamp(p)) for p in picos_chile(df)]
    hallazgos.append("**Olas de Chile (picos MA7 casos/día):**\n")
    for p in picos:
        fecha = chl_ma7.index[p]
        hallazgos.append(f"- {fecha.date()}: MA7 = {chl_ma7.iloc[p]:,.0f} casos/día")
    hallazgos.append("")
    orden_c = acum.reindex(SURAMERICA)["casos_100k"].rank(ascending=False,method="min")
    orden_d = acum.reindex(SURAMERICA)["fallecidos_100k"].rank(ascending=False,method="min")
    hallazgos.append(f"Chile: posición {orden_c['CHL']:.0f} en casos y {orden_d['CHL']:.0f} en fallecidos por 100.000 entre los países con dato. Se usa la última fila, no el máximo histórico. Las tasas dependen de la cobertura y del testeo.\n")

    # --- Gráfico 1: comparación de tasas ---
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    orden = acum.reindex(SURAMERICA).sort_values("casos_100k")
    colores = ["#b3543f" if p == "CHL" else "#4a6fa5" for p in orden.index]
    axes[0].barh([NOMBRES[p] for p in orden.index], orden["casos_100k"], color=colores)
    axes[0].set_xlabel("Casos acumulados por 100.000 hab.")
    axes[0].set_title("Incidencia acumulada, 2020-03-03 a 2023-03-09")
    axes[0].grid(axis="x", alpha=0.3)
    orden_d = acum.reindex(SURAMERICA).sort_values("fallecidos_100k")
    colores_d = ["#b3543f" if p == "CHL" else "#4a6fa5" for p in orden_d.index]
    axes[1].barh([NOMBRES[p] for p in orden_d.index], orden_d["fallecidos_100k"], color=colores_d)
    axes[1].set_xlabel("Fallecidos acumulados por 100.000 hab.")
    axes[1].set_title("Mortalidad aparente acumulada")
    axes[1].grid(axis="x", alpha=0.3)
    fig_guardada("fig_p1_suramerica.png")

    # --- Gráfico 2: olas de Chile ---
    fig, ax = plt.subplots(figsize=(13, 5.2))
    muertes_ma7 = ma7(muertes(df, "CHL"))
    ax.plot(chl_ma7.index, chl_ma7.values, color="#8a2be2", linewidth=1.6, label="Casos nuevos (MA7)")
    ax.set_ylabel("Casos nuevos por día (media móvil 7 días)")
    ax.set_xlabel("")
    ax2 = ax.twinx()
    ax2.plot(muertes_ma7.index, muertes_ma7.values, color="#c0392b", linewidth=1.3,
             alpha=0.75, label="Fallecidos (MA7)")
    ax2.set_ylabel("Fallecidos por día (media móvil 7 días)")
    for p in picos:
        fecha = chl_ma7.index[p]
        ax.annotate(fecha.strftime("%Y-%m"), xy=(fecha, chl_ma7.iloc[p]),
                    xytext=(0, 8), textcoords="offset points", ha="center", fontsize=8)
    ax.set_title("Chile — olas de la pandemia (casos y fallecidos, MA7)")
    ax.grid(alpha=0.25)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=9)
    fig_guardada("fig_p1_chile_olas.png")


def p2(hallazgos: list[str]) -> None:
    con = duckdb.connect(str(DW), read_only=True)
    reg = con.execute("""
        SELECT territorio_key AS region,
               max(confirmed) FILTER (WHERE fecha=DATE '2023-03-09') -
               max(confirmed) FILTER (WHERE fecha=DATE '2020-05-31') AS casos,
               max(deaths) FILTER (WHERE fecha=DATE '2023-03-09') -
               max(deaths) FILTER (WHERE fecha=DATE '2020-05-31') AS fallecidos,
               max(population) AS poblacion, max(lat) AS lat, max(long) AS long
        FROM fact_covid f JOIN dim_territorio t USING (territorio_id)
        WHERE t.pais_iso3='CHL' AND t.nivel='region_estado'
        GROUP BY 1
    """).df()
    con.close()
    reg = reg[reg["region"] != "Unknown, Chile"].copy()
    reg["casos_100k"] = 1e5 * reg["casos"] / reg["poblacion"]
    reg["fallecidos_100k"] = 1e5 * reg["fallecidos"] / reg["poblacion"]
    reg = reg.sort_values("fallecidos_100k", ascending=False).reset_index(drop=True)
    reg.to_csv(REPORTES / "p2_regiones.csv",index=False)

    hallazgos.append("## P2 — Regiones de Chile (desde junio 2020)\n")
    hallazgos.append("| Región | Casos/100.000 | Fallecidos/100.000 | Posición (fallec./100k) |")
    hallazgos.append("|---|---|---|---|")
    for i, r in reg.iterrows():
        hallazgos.append(f"| {r['region'].replace(', Chile', '')} | {r['casos_100k']:,.0f} | "
                         f"{r['fallecidos_100k']:,.1f} | {i + 1} |")
    hallazgos.append("")
    bio = reg[reg.region.eq("Biobio, Chile")]
    if len(bio):
        hallazgos.append(f"Biobío: {bio.fallecidos_100k.iloc[0]:.1f} fallecidos/100k, posición {bio.index[0]+1} de {len(reg)}. Cambio neto del acumulado entre 31-05-2020 y 09-03-2023; incluye correcciones firmadas. Sin dato en un extremo, no se calcula.\n")

    fig, ax = plt.subplots(figsize=(11, 6.5))
    orden = reg.sort_values("fallecidos_100k")
    colores = ["#b3543f" if r == "Biobio, Chile" else "#4a6fa5" for r in orden["region"]]
    ax.barh([r.replace(", Chile", "") for r in orden["region"]], orden["fallecidos_100k"], color=colores)
    ax.set_xlabel("Fallecidos por 100.000 hab. (jun-2020 a mar-2023)")
    ax.set_title("Chile — mortalidad regional aparente (Biobío en rojo)")
    ax.grid(axis="x", alpha=0.3)
    fig_guardada("fig_p2_regiones.png")

    fig, ax = plt.subplots(figsize=(8, 9))
    sizes = 30 + 400 * reg["casos_100k"] / reg["casos_100k"].max()
    sc = ax.scatter(reg["long"], reg["lat"], s=sizes, c=reg["fallecidos_100k"],
                    cmap="YlOrRd", alpha=0.85, edgecolor="#333", linewidth=0.6)
    for _, r in reg.iterrows():
        ax.annotate(r["region"].replace(", Chile", ""), (r["long"], r["lat"]),
                    textcoords="offset points", xytext=(6, 0), fontsize=7)
    ax.set_title("Chile — burbujas por incidencia; color = fallecidos/100.000")
    ax.set_xlabel("Longitud")
    ax.set_ylabel("Latitud")
    ax.set_xlim(-73.9, -66.6)
    plt.colorbar(sc, label="Fallecidos por 100.000 hab.")
    ax.grid(alpha=0.25)
    fig_guardada("fig_p2_mapa_chile.png")


def p3(df: pd.DataFrame, hallazgos: list[str]) -> None:
    con = duckdb.connect(str(DW), read_only=True)
    vac = con.execute("""
        SELECT iso3, strftime(fecha, '%Y-%m') AS mes,
               arg_max(people_vaccinated_per_hundred,fecha) AS pct_al_menos_una,
               arg_max(people_fully_vaccinated_per_hundred,fecha) AS pct_completas
        FROM vacunacion
        WHERE NOT es_agregado
        GROUP BY 1, 2
    """).df()
    con.close()

    hallazgos.append("## P3 — Letalidad aparente antes y después de la vacunación\n")
    fig, axes = plt.subplots(2, 2, figsize=(14, 9), sharex=False)
    for ax, pais in zip(axes.ravel(), ["CHL", "PER", "USA", "BRA"]):
        sub = df.loc[pais]
        nuevos_p = nuevos(df, pais)
        muertes_p = muertes(df, pais)
        mensual = cfr_pareada(nuevos_p,muertes_p,"MS")
        mensual.to_csv(REPORTES / f"p3_cfr_{pais}.csv")
        v = vac[vac["iso3"] == pais].set_index("mes")["pct_completas"]
        meses = mensual.index.strftime("%Y-%m")
        vac_m = pd.Series([v.get(m, np.nan) for m in meses], index=mensual.index)
        ax.bar(mensual.index, vac_m, width=25, color="#b9d7a5",
               alpha=0.9, label="% vacunación completa (OWID)")
        ax.set_ylabel("% población vacunada (completa)")
        ax.set_ylim(0, 100)
        ax2 = ax.twinx()
        ax2.plot(mensual.index, mensual["cfr"], color="#8a2be2", linewidth=1.6,
                 marker="o", markersize=3, label="CFR mensual (fallec./casos)")
        ax2.set_ylabel("Fallecidos por caso, %")
        ax.set_title(NOMBRES.get(pais, pais))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.grid(alpha=0.25)
    fig.suptitle("Letalidad aparente (CFR mensual) y cobertura de vacunación — Chile, Perú, EE.UU. y Brasil",
                 fontsize=10)
    fig_guardada("fig_p3_letalidad.png")

    c,d=nuevos(df,"CHL"),muertes(df,"CHL")
    antes=cfr_pareada(c.loc[:"2021-01-31"],d.loc[:"2021-01-31"])
    despues=cfr_pareada(c.loc["2021-06-01":],d.loc["2021-06-01":])
    hallazgos.append(f"Chile: CFR aparente pre-febrero 2021 {antes:.2f} %, desde junio 2021 {despues:.2f} %. Sólo días con casos y muertes válidos en ambas series. No equivale a letalidad individual: testeo, rezago, registro, variantes y vacunación pueden influir. No se atribuye causalidad.\n")


def p4(hallazgos: list[str]) -> None:
    df = pd.read_csv(REPORTES / "calidad_pais.csv")
    hallazgos.append("## P4 — Confiabilidad de los datos de cada país\n")
    hallazgos.append("Los 10 países con peor índice de calidad (de R2; ver diccionario §5):\n")
    hallazgos.append("| País | Índice | Retrocesos | Días con gap >7d | Fallecidos>casos | Negativas | CFR>100 |")
    hallazgos.append("|---|---|---|---|---|---|---|")
    for _, r in df.nsmallest(10, "indice").iterrows():
        hallazgos.append(f"| {r['pais_iso3']} | {r['indice']} | {int(r['retrocesos'])} | "
                         f"{int(r['gaps_largos'])} | {int(r['deaths_gt_confirmed'])} | "
                         f"{int(r['negativas'])} | {int(r['cfr_100'])} |")
    hallazgos.append("")
    hallazgos.append(
        "**Decisiones:** (1) los retrocesos se conservan y se marcan (`retroceso_*`), nunca se "
        "borran ni se anclan a cero; (2) los días de corrección masiva (2022-05-23) se excluyen "
        "de promedios y modelos; (3) `deaths>confirmed` se marca sin corregir (Reino Unido "
        "jun-2020; Perú jun-2021); (4) las filas negativas crudas se excluyen de análisis; "
        "(5) para tasas y rankings se usan países con población conocida; los `especial` no "
        "entran en comparaciones.\n")


def p5(df, hallazgos):
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score
    # Weekly calendar incidence; >=4 valid days; no filling missing with zero.
    curvas, meta = {}, []
    for pais, sub in df.groupby(level=0):
        if pais in NO_TASAS: continue
        sub=sub.droplevel(0)
        fin=cierre(sub)
        if not (pd.notna(fin.poblacion) and fin.poblacion>0 and pd.notna(fin.confirmed) and fin.confirmed>=100000 and pd.notna(fin.deaths)):
            continue
        n=diario(sub,pais)
        sem=n.resample("W").mean().where(n.resample("W").count()>=4)*1e5/fin.poblacion
        sem=sem.reindex(pd.date_range("2020-01-26","2023-03-05",freq="W"))
        if sem.notna().mean()<.65 or not sem.max()>0: continue
        curvas[pais]=sem/sem.max()
        meta.append({"iso3":pais,"casos_100k":1e5*fin.confirmed/fin.poblacion,
                     "fallecidos_100k":1e5*fin.deaths/fin.poblacion,
                     "cfr":100*fin.deaths/fin.confirmed,"cobertura":sem.notna().mean()})
    F=pd.DataFrame(curvas).T
    # Retain weeks observed in >=80% of cohort; median imputation only in clustering.
    F=F.loc[:,F.notna().mean()>=.8]
    faltantes=F.isna().sum(axis=1)
    F=F.fillna(F.median())
    if len(F)<4 or F.shape[1]<2: raise ValueError("Cohorte P5 insuficiente")
    resultados=[]
    modelos={}
    for k in range(2,min(7,len(F))):
        km=KMeans(n_clusters=k,random_state=42,n_init=10).fit(F)
        if 1<len(set(km.labels_))<len(F):
            resultados.append({"k":k,"silueta":silhouette_score(F,km.labels_)})
            modelos[k]=km
    scores=pd.DataFrame(resultados)
    mejor=int(scores.loc[scores.silueta.idxmax(),"k"])
    km=modelos[mejor]
    tabla=pd.DataFrame(meta).set_index("iso3").reindex(F.index)
    tabla["grupo"]=km.labels_
    tabla["semanas_imputadas"]=faltantes
    tabla.to_csv(REPORTES/"p5_asignaciones.csv")
    scores.to_csv(REPORTES/"p5_siluetas.csv",index=False)
    pd.DataFrame(km.cluster_centers_,columns=F.columns).to_csv(REPORTES/"p5_centroides.csv",index_label="grupo")
    F.to_csv(REPORTES/"p5_curvas.csv")
    resumen=tabla.groupby("grupo").agg(paises=("casos_100k","size"),casos_100k=("casos_100k","mean"),fallecidos_100k=("fallecidos_100k","mean"),cfr=("cfr","mean"))
    resumen.to_csv(REPORTES/"p5_grupos.csv")
    hallazgos.append("## P5 — Clustering de curvas semanales normalizadas\n")
    hallazgos.append(f"k={mejor}, silueta={scores.silueta.max():.3f}, {len(F)} países y {F.shape[1]} semanas. Cohorte >=100.000 casos (sesgo hacia países grandes); cobertura >=65%; semanas presentes en >=80% de países; faltantes restantes imputados por mediana de semana sólo para clustering. Etiquetas arbitrarias.\n")
    hallazgos.append("| Grupo | Países | Casos/100k medio | Muertes/100k medio | CFR media |\n|---|---|---|---|---|")
    for i,r in resumen.iterrows():
        hallazgos.append(f"| {i} | {int(r.paises)} | {r.casos_100k:.0f} | {r.fallecidos_100k:.1f} | {r.cfr:.2f} |")
    if "CHL" in tabla.index: hallazgos.append(f"Chile: grupo {tabla.loc['CHL','grupo']}.\n")
    dim=PCA(n_components=2).fit_transform(F)
    fig,ax=plt.subplots(figsize=(9,6))
    ax.scatter(dim[:,0],dim[:,1],c=km.labels_,cmap="tab10")
    if "CHL" in F.index:
        i=F.index.get_loc("CHL");ax.annotate("CHL",dim[i])
    ax.set(xlabel="PC1",ylabel="PC2",title=f"KMeans de curvas semanales (k={mejor})")
    fig_guardada("fig_p5_clusters.png")


def p6(hallazgos, df):
    hallazgos.append("## P6 — Pronóstico y alerta retrospectiva\n")
    cortes=["2020-09-15","2021-03-15","2021-12-01","2022-01-15","2022-02-01"]
    bt=backtest("CHL",cortes,14)
    bt.to_csv(REPORTES/"p6_backtest.csv",index=False)
    hallazgos.append("MAPE con max(real,1), verdad observada sin interpolar; cobertura por corte.")
    hallazgos.append("| Corte | Días válidos | MAE base | MAPE base | MAE Holt | MAPE Holt | Estado |\n|---|---|---|---|---|---|---|")
    for _,r in bt.iterrows():
        hallazgos.append(f"| {r.corte} | {r.evaluables} | {r.get('base_mae')} | {r.get('base_mape')} | {r.get('holt_mae')} | {r.get('holt_mape')} | {r.estado_holt} |")
    olas=picos_chile(df)
    ev=[evaluar_alerta("CHL",olas,ventana_deteccion=v) for v in (14,28,42,100)]
    (REPORTES/"p6_alertas.json").write_text(json.dumps(ev,ensure_ascii=False,indent=2),encoding="utf-8")
    hallazgos.append("\nPicos calculados de MA7: "+", ".join(olas)+". Asociación retrospectiva, no predicción de variante.")
    hallazgos.append("| Ventana | Episodios | Picos asociados | Falsas | Alzas menores | Censuradas |\n|---|---|---|---|---|---|")
    for e in ev:
        hallazgos.append(f"| {e['ventana']} | {e['activaciones']} | {sum(v['activaciones']>0 for v in e['olas'].values())} | {len(e['falsas_alarmas'])} | {len(e['alzas_menores_sin_ola_mayor'])} | {len(e['censuradas'])} |")
    hallazgos.append("El corte de diciembre sólo evalúa los 14 días posteriores, no el pico de febrero. Umbrales retrospectivos no validados prospectivamente.")
    fc=comparar_pronostico("CHL","2022-01-15",14)
    fc.to_csv(REPORTES/"p6_demostracion.csv",index=False)
    fig,ax=plt.subplots(figsize=(12,5))
    ax.plot(fc.fecha,fc.actual,label="Real observado",marker="o")
    ax.plot(fc.fecha,fc.base_ma7,label="Base MA7",ls=":")
    ax.plot(fc.fecha,fc.holt,label=fc.estado_holt.iloc[0],ls="--")
    ax.fill_between(fc.fecha,fc.limite_inferior,fc.limite_superior,alpha=.2,label="Banda residual aproximada")
    ax.set(title="Chile — corte 15-01-2022, horizonte 14 días",ylabel="Casos diarios")
    ax.legend();fig_guardada("fig_p6_pronostico.png")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    REPORTES.mkdir(exist_ok=True)
    df = cargar_nacional()
    hallazgos: list[str] = ["# Hallazgos P1–P6 — Sala de crisis COVID-19 (recalculado)\n"]
    p1(df, hallazgos)
    p2(hallazgos)
    p3(df, hallazgos)
    p4(hallazgos)
    p5(df, hallazgos)
    p6(hallazgos,df)

    REPORTES.mkdir(exist_ok=True)
    salida = REPORTES / "hallazgos_p1_p6.md"
    salida.write_text("\n".join(hallazgos), encoding="utf-8")
    print(f"\nEscrito {salida}")
    print("Figuras:", ", ".join(sorted(p.name for p in REPORTES.glob("fig_*.png"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
