"""Tablero público R6/R7: consultas al corte y demostración histórica."""
from __future__ import annotations
import os
import sys
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from modelos import alerta, comparar_pronostico, SerieNoDisponible, _metricas
from metricas import diario, ma7
from publicacion import publicar_corte, motivo_reserva, conteo_publico, etiqueta_protegida, COMPLEMENTO_CHILE

DW=Path(os.environ.get("COVID_DW",str(ROOT/"data/dw/covid.duckdb")))
FECHA_MIN=pd.Timestamp("2020-01-22")
FECHA_MAX=pd.Timestamp("2023-03-09")
st.set_page_config(page_title="Sala de crisis COVID-19",layout="wide")
NOMBRES_PAIS = {
    "ARG": "Argentina", "AUS": "Australia", "AUT": "Austria", "BEL": "Bélgica",
    "BGR": "Bulgaria", "BOL": "Bolivia", "BRA": "Brasil", "CAN": "Canadá",
    "CHL": "Chile", "CHN": "China", "COL": "Colombia", "CUB": "Cuba",
    "CZE": "Chequia", "DEU": "Alemania", "DNK": "Dinamarca", "ECU": "Ecuador",
    "ESP": "España", "FRA": "Francia", "GBR": "Reino Unido", "GRC": "Grecia",
    "HUN": "Hungría", "IND": "India", "IRL": "Irlanda", "ITA": "Italia",
    "JPN": "Japón", "KOR": "Corea del Sur", "MEX": "México", "NLD": "Países Bajos",
    "NOR": "Noruega", "NZL": "Nueva Zelanda", "PER": "Perú", "POL": "Polonia",
    "PRT": "Portugal", "ROU": "Rumanía", "RUS": "Rusia", "SVK": "Eslovaquia",
    "SWE": "Suecia", "TUR": "Turquía", "UKR": "Ucrania", "URY": "Uruguay",
    "USA": "EE.UU.", "VEN": "Venezuela", "ZAF": "Sudáfrica",
}

def consulta(sql,params=None):
    # Separate read-only connections avoid shared concurrent cursor state.
    with duckdb.connect(str(DW),read_only=True) as con:
        return con.execute(sql,params or []).df()

@st.cache_data(ttl=300)
def paises():
    d=consulta("SELECT DISTINCT pais_iso3 FROM v_nacional_acum ORDER BY 1")
    return d.pais_iso3.tolist()

@st.cache_data(ttl=300)
def regiones_chile():
    d=consulta("""SELECT territorio_key FROM dim_territorio
        WHERE pais_iso3='CHL' AND nivel='region_estado'
        AND territorio_key<>'Unknown, Chile' ORDER BY 1""")
    return d.territorio_key.tolist()

@st.cache_data(ttl=300)
def complementos():
    # Fixed complementary reserve prevents subtraction across all cut dates.
    d=consulta("""SELECT count(*) AS n FROM fact_covid f
        JOIN dim_territorio t USING(territorio_id)
        WHERE territorio_key='Unknown, Chile'
        AND (confirmed BETWEEN 1 AND 4 OR deaths BETWEEN 1 AND 4
          OR abs(new_confirmed) BETWEEN 1 AND 4 OR abs(new_deaths) BETWEEN 1 AND 4)""")
    return (COMPLEMENTO_CHILE,) if d.n.iloc[0]>0 else ()

@st.cache_data(ttl=300)
def serie(territorio,fecha):
    if len(territorio)==3 and territorio.isupper():
        d=consulta("""SELECT fecha,confirmed,deaths,new_confirmed,new_deaths,poblacion,
                      granularidad,conflictos_incluidos
                      FROM v_nacional_dia WHERE pais_iso3=? AND fecha<=? ORDER BY fecha""",[territorio,fecha])
    else:
        d=consulta("""SELECT f.fecha,f.confirmed,f.deaths,f.new_confirmed,f.new_deaths,
                      t.population AS poblacion,'regional' AS granularidad,
                      CAST(f.conflicto AS INTEGER) AS conflictos_incluidos
                      FROM fact_covid f JOIN dim_territorio t USING(territorio_id)
                      WHERE territorio_key=? AND fecha<=? ORDER BY fecha""",[territorio,fecha])
    d["fecha"]=pd.to_datetime(d.fecha)
    return d.set_index("fecha")

@st.cache_data(ttl=300)
def corte_mundial(fecha):
    d=consulta("""WITH n AS (
          SELECT pais_iso3 AS territorio,fecha,confirmed,deaths,poblacion
          FROM v_nacional_acum WHERE fecha<=?
          QUALIFY row_number() OVER(PARTITION BY pais_iso3 ORDER BY fecha DESC)=1
        ), geo AS (
          SELECT pais_iso3 AS territorio,
            coalesce(max(lat) FILTER(WHERE nivel='pais'),avg(lat)) AS lat,
            coalesce(max(long) FILTER(WHERE nivel='pais'),avg(long)) AS long
          FROM dim_territorio WHERE pais_iso3 IS NOT NULL GROUP BY 1
        ) SELECT n.*,g.lat,g.long FROM n LEFT JOIN geo g USING(territorio)""",[fecha])
    return publicar_corte(d)

@st.cache_data(ttl=300)
def corte_chile(fecha):
    d=consulta("""SELECT territorio_key AS territorio,f.fecha,f.confirmed,f.deaths,
               t.population AS poblacion,t.lat,t.long
        FROM fact_covid f JOIN dim_territorio t USING(territorio_id)
        WHERE f.fecha<=? AND t.pais_iso3='CHL' AND t.nivel='region_estado'
        AND territorio_key<>'Unknown, Chile'
        QUALIFY row_number() OVER(PARTITION BY f.territorio_id ORDER BY f.fecha DESC)=1""",[fecha])
    return publicar_corte(d,complementos())

def tasa_txt(v):
    return f"{v:,.1f}" if pd.notna(v) and np.isfinite(v) else "Sin dato"

def mapa(d,regional=False):
    geo=d.dropna(subset=["lat","long"]).copy()
    geo=geo[geo.lat.between(-90,90)&geo.long.between(-180,180)]
    geo=geo[~(geo.lat.eq(0)&geo.long.eq(0))]
    fig=go.Figure()
    visibles=geo[geo.casos_100k.notna() & geo.reserva.eq("")]
    if len(visibles):
        fig.add_trace(go.Scattergeo(lat=visibles.lat.tolist(),lon=visibles.long.tolist(),
            text=[f"{k}<br>Casos/100k: {v:,.1f}<br>Último reporte: {str(f)[:10]}" for k,v,f in zip(visibles.territorio,visibles.casos_100k,visibles.fecha)],
            hovertemplate="%{text}<extra></extra>",mode="markers",name="Tasa disponible",
            marker=dict(size=(5+np.sqrt(visibles.casos_100k.clip(lower=0))/13).clip(5,28).tolist(),
                color=visibles.casos_100k.tolist(),colorscale="YlOrRd",showscale=True,
                colorbar=dict(title="Casos/100k"),line=dict(width=.5,color="#444"))))
    ocultos=geo[~geo.index.isin(visibles.index)]
    if len(ocultos):
        fig.add_trace(go.Scattergeo(lat=ocultos.lat.tolist(),lon=ocultos.long.tolist(),
            text=[f"{k}<br>{r or 'Tasa no disponible'}" for k,r in zip(ocultos.territorio,ocultos.reserva)],
            hovertemplate="%{text}<extra></extra>",mode="markers",name="Reservado / sin tasa",
            marker=dict(size=7,color="#8a929d",symbol="circle-open")))
    if regional:
        fig.update_geos(projection_type="mercator",lataxis_range=[-57,-16],lonaxis_range=[-76,-65],
                       showland=True,landcolor="#f0f1ed",showcountries=True)
    else:
        fig.update_geos(scope="world",projection_type="natural earth",showland=True,landcolor="#f0f1ed")
    fig.update_layout(title="Mapa regional de Chile" if regional else "Mapa mundial",
                      height=600 if regional else 470,margin=dict(l=5,r=5,t=45,b=5))
    st.plotly_chart(fig,width="stretch",key="mapa_chile" if regional else "mapa_mundial")
    st.caption(f"{len(geo)}/{len(d)} entidades con coordenadas válidas. Marcadores grises sin magnitud numérica.")

def tabla_corte(d):
    # Ranking computed after masking: reserved entities have no ordinal rank.
    t=d.sort_values("casos_100k",ascending=False,na_position="last").copy()
    t["Casos"]=t.casos_publicos
    t["Fallecidos"]=t.muertes_publicas
    t["Casos/100k"]=[("Reservado" if r else tasa_txt(v)) for v,r in zip(t.casos_100k,t.reserva)]
    t["Fallecidos/100k"]=[("Reservado" if r else tasa_txt(v)) for v,r in zip(t.muertes_100k,t.reserva)]
    t["Último reporte"]=pd.to_datetime(t.fecha).dt.strftime("%Y-%m-%d")
    t=t.rename(columns={"territorio":"Territorio","reserva":"Advertencia"})
    st.dataframe(t[["Territorio","Último reporte","Casos","Fallecidos","Casos/100k","Fallecidos/100k","Advertencia"]],
                 hide_index=True,width="stretch")

def panel_territorio(d,territorio,desde,corte,reserva):
    st.subheader(f"{territorio} — situación al {corte.date()}")
    if d.empty:
        st.warning("Sin datos para este territorio al corte seleccionado.")
        return
    if reserva:
        st.warning(f"Supresión obligatoria: {reserva}. Conteos 1–4 se muestran como <5; serie numérica y derivados reservados para impedir diferencias temporales.")
        u=d.iloc[-1]
        st.text(f"Casos: {etiqueta_protegida(u.confirmed,reserva)} · Fallecidos: {etiqueta_protegida(u.deaths,reserva)}")
        return
    u=d.iloc[-1]
    st.caption(f"Último reporte: {d.index[-1].date()} · Granularidad: {u.granularidad}")
    if d.index[-1]<corte: st.warning("La última observación es anterior al corte; no se interpreta como cero.")
    if pd.isna(u.confirmed) or pd.isna(u.deaths): st.warning("Métrica ausente o en cuarentena; no se imputa.")
    pob=u.poblacion
    c1,c2,c3,c4,c5=st.columns(5)
    c1.metric("Casos acumulados",conteo_publico(u.confirmed))
    c2.metric("Fallecidos acumulados",conteo_publico(u.deaths))
    c3.metric("Casos / 100.000",tasa_txt(1e5*u.confirmed/pob) if pd.notna(pob) and pob>0 and pd.notna(u.confirmed) and u.confirmed>=0 else "Sin dato")
    c4.metric("Fallecidos / 100.000",tasa_txt(1e5*u.deaths/pob) if pd.notna(pob) and pob>0 and pd.notna(u.deaths) and u.deaths>=0 else "Sin dato")
    c5.metric("CFR aparente",f"{100*u.deaths/u.confirmed:.2f} %" if pd.notna(u.confirmed) and pd.notna(u.deaths) and u.confirmed>0 and u.deaths>=0 else "Sin dato")
    n=ma7(diario(d,territorio,"confirmed")).loc[desde:corte]
    m=ma7(diario(d,territorio,"deaths")).loc[desde:corte]
    fig=go.Figure()
    fig.add_scatter(x=n.index,y=n,name="Casos MA7",connectgaps=False)
    fig.add_scatter(x=m.index,y=m,name="Fallecidos MA7",yaxis="y2",connectgaps=False)
    fig.update_layout(title="Tendencias: media móvil de siete días calendario",
                      yaxis=dict(title="Casos/día"),yaxis2=dict(title="Fallecidos/día",overlaying="y",side="right"),
                      hovermode="x unified",height=420)
    st.plotly_chart(fig,width="stretch",key="tendencia")
    datos=d.loc[desde:corte].tail(10)[["confirmed","deaths","new_confirmed","new_deaths"]].copy()
    for c in datos: datos[c]=datos[c].map(conteo_publico)
    st.dataframe(datos.rename(columns={"confirmed":"Casos acum.","deaths":"Fallecidos acum.",
                                      "new_confirmed":"Delta diario casos","new_deaths":"Delta diario fallecidos"}),width="stretch")
    st.caption("Las diferencias firmadas se conservan en la tabla; la MA7 excluye retrocesos, brechas y correcciones catalogadas.")

def panel_desafio(territorio,corte,reserva):
    st.subheader("Pronóstico y alerta temprana")
    st.caption("Ajuste con datos hasta el corte inclusive. Observaciones posteriores sólo para evaluación retrospectiva, nunca para entrenar.")
    if reserva:
        st.warning("Pronóstico, alerta y derivados reservados por política de publicación.")
        return
    st.code(f"alerta({territorio!r}, {str(corte.date())!r})\npronosticar({territorio!r}, {str(corte.date())!r}, 14)",language="python")
    try:
        e=alerta(territorio,corte)
        st.metric("Alerta temprana",e["estado"].upper())
        if e["evaluable"]:
            st.write(f"Variación semanal: {e['variacion_semanal']:+.1%} · Incidencia MA7: {e['incidencia_ma7_por_100k']:.1f}/100.000")
        st.caption("Umbral: +30 % semanal e incidencia ≥6 casos/100.000/día. Sin denominador o datos suficientes: no evaluable.")
        fc=comparar_pronostico(territorio,corte,14)
    except SerieNoDisponible as e:
        st.warning(str(e))
        return
    fig=go.Figure()
    fig.add_scatter(x=fc.fecha,y=fc.actual,name="Real observado (posterior)",mode="lines+markers",connectgaps=False)
    fig.add_scatter(x=fc.fecha,y=fc.base_ma7,name="Base MA7",line=dict(dash="dot"))
    fig.add_scatter(x=fc.fecha,y=fc.holt,name=fc.estado_holt.iloc[0],line=dict(dash="dash"))
    fig.update_layout(title="Comparación por fecha · horizonte 14 días",yaxis_title="Casos diarios",height=420)
    st.plotly_chart(fig,width="stretch",key="pronostico")
    base=_metricas(fc.actual,fc.base_ma7)
    holt=_metricas(fc.actual,fc.holt)
    st.write(f"Observaciones evaluables: {holt['n']}/14 · Entrenamiento: {fc.n_entrenamiento.iloc[0]} días · Imputados sólo en ajuste: {fc.n_imputados.iloc[0]}")
    if holt["n"]:
        st.dataframe(pd.DataFrame([{"Modelo":"Base MA7",**base},{"Modelo":fc.estado_holt.iloc[0],**holt}]),hide_index=True,width="stretch")
        st.caption("MAE en casos/día; MAPE con piso 1 puede inflarse ante ceros. WMAPE y MAPE de positivos complementan. No se imputa la realidad.")
    else:
        st.info("No hay observaciones posteriores evaluables.")
    st.dataframe(fc[["fecha","actual","base_ma7","holt"]],hide_index=True,width="stretch")

@st.cache_data(ttl=300)
def calidad_al_corte(corte):
    # No look-ahead in quality counters displayed at a selected cutoff.
    return consulta("""SELECT count(*) AS hechos,
        count(*) FILTER(WHERE conflicto) AS cuarentena,
        count(*) FILTER(WHERE retroceso_confirmed OR retroceso_deaths) AS retrocesos,
        count(*) FILTER(WHERE confirmed IS NULL) AS casos_nulos,
        count(*) FILTER(WHERE deaths IS NULL) AS muertes_nulas
        FROM fact_covid WHERE fecha<=?""",[corte]).iloc[0].to_dict()

def panel_calidad(corte):
    st.subheader("Calidad y advertencias")
    m=calidad_al_corte(corte)
    a,b,c=st.columns(3)
    a.metric("Hechos al corte",f"{m['hechos']:,.0f}")
    b.metric("Conflictos en cuarentena",f"{m['cuarentena']:,.0f}")
    c.metric("Retrocesos marcados",f"{m['retrocesos']:,.0f}")
    st.write(f"Casos nulos: {m['casos_nulos']:,.0f} · Fallecidos nulos: {m['muertes_nulas']:,.0f}")
    st.markdown("""
- JHU: reportes históricos hasta 09-03-2023; las cifras son notificaciones, no infecciones reales.
- Los retrocesos y conflictos se conservan para auditoría; no se inventan observaciones. La CFR depende del testeo, rezago y registro.
- Población de referencia UID, no estimación dinámica. Tasas sin denominador válido no se calculan.
- Regla R6: población menor a 5.000 o desconocida; no publicar conteos 1–4 ni derivados. Se reserva la serie completa y, cuando corresponde, Aysén como complemento de Unknown.
- OWID y OxCGRT aportan contexto por ISO3; no prueban causalidad. El índice de calidad es heurístico.
- Datos agregados; sin microdatos personales. Política académica de divulgación, no garantía de anonimato ni certificación jurídica.
- Marco chileno al 29-11-2026: Ley 19.628; Ley 21.719 con vigencia diferida al 15-10-2027 por Ley 21.855. [Texto oficial BCN](https://www.bcn.cl/leychile/navegar?idNorma=1230520). Los umbrales R6 son del proyecto, no un umbral legal universal.
""")
    st.warning("El tablero no es una herramienta clínica ni un sistema de alerta validado prospectivamente.")

def aplicacion():
    st.title("Sala de crisis COVID-19")
    st.caption("JHU CSSE · 1.143 reportes · 22-01-2020 a 09-03-2023")
    if not DW.exists():
        st.error("DW no encontrado. Reconstruir los datos según README.md.")
        return
    st.sidebar.header("Filtros")
    corte=pd.Timestamp(st.sidebar.date_input("Fecha de corte",value=FECHA_MAX.date(),
        min_value=FECHA_MIN.date(),max_value=FECHA_MAX.date(),key="corte"))
    desde=pd.Timestamp(st.sidebar.date_input("Inicio de tendencia",value=FECHA_MIN.date(),
        min_value=FECHA_MIN.date(),max_value=FECHA_MAX.date(),key="desde"))
    if desde>corte:
        st.warning("El inicio de tendencia debe ser anterior o igual al corte.")
        return
    nivel=st.sidebar.radio("Nivel",["País (mundo)","Región de Chile"],key="nivel")
    if nivel=="País (mundo)":
        opts=paises()
        territorio=st.sidebar.selectbox("Territorio",opts,index=opts.index("CHL") if "CHL" in opts else 0,
          format_func=lambda p:f"{p} — {NOMBRES_PAIS.get(p,p)}",key="pais")
    else:
        opts=regiones_chile()
        territorio=st.sidebar.selectbox("Región de Chile",opts,index=opts.index("Biobio, Chile") if "Biobio, Chile" in opts else 0,key="region")
    st.sidebar.info("Supresión obligatoria activa · sin opción de desactivación.")
    d=serie(territorio,corte)
    reserva=motivo_reserva(d.poblacion.iloc[-1] if len(d) else np.nan,territorio in complementos())
    t1,t2,t3,t4,t5=st.tabs(["Situación","Mapa mundial","Mapa de Chile","Pronóstico y alerta","Calidad"])
    with t1: panel_territorio(d,territorio,desde,corte,reserva)
    with t2:
        st.subheader(f"Mundo al {corte.date()} · acumulados")
        mundo=corte_mundial(corte)
        if len(mundo): mapa(mundo);tabla_corte(mundo)
        else: st.info("No hay observaciones mundiales al corte.")
    with t3:
        st.subheader(f"Chile regional al {corte.date()} · acumulados")
        reg=corte_chile(corte)
        if len(reg): mapa(reg,True);tabla_corte(reg)
        else: st.info("Sin datos regionales antes del 20-05-2020.")
        st.caption("Unknown no forma parte del mapa; las reservas complementarias evitan reconstruir conteos por resta del total nacional.")
    with t4:
        if d.empty: st.warning("Sin datos históricos para pronosticar al corte seleccionado.")
        else: panel_desafio(territorio,corte,reserva)
    with t5: panel_calidad(corte)

if __name__=="__main__":
    aplicacion()
