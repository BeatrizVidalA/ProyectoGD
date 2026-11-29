"""Comprueba coherencia entre DW y productos analíticos recién calculados."""
from pathlib import Path
import json
import duckdb
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score

R = Path("reports")


def main():
    with duckdb.connect("data/dw/covid.duckdb",read_only=True) as con:
        p1=pd.read_csv(R/"p1_cierre_paises.csv")
        chile=p1.loc[p1.pais_iso3.eq("CHL")].iloc[0]
        c,d=con.execute("""SELECT confirmed,deaths FROM v_nacional_acum
                           WHERE pais_iso3='CHL' ORDER BY fecha DESC LIMIT 1""").fetchone()
        assert (chile.casos,chile.fallecidos)==(c,d)
        reg=pd.read_csv(R/"p2_regiones.csv")
        assert len(reg)==16 and reg.region.is_unique
        bio=reg.loc[reg.region.eq("Biobio, Chile")].iloc[0]
        cambio=con.execute("""SELECT max(f.deaths) FILTER(WHERE fecha=DATE '2023-03-09')
               - max(f.deaths) FILTER(WHERE fecha=DATE '2020-05-31')
               FROM fact_covid f JOIN dim_territorio t USING(territorio_id)
               WHERE territorio_key='Biobio, Chile'""").fetchone()[0]
        assert bio.fallecidos==cambio
    cfr=pd.read_csv(R/"p3_cfr_CHL.csv")
    validos=cfr.casos.gt(0) & cfr.muertes.notna()
    assert np.allclose(cfr.loc[validos,"cfr"],100*cfr.loc[validos,"muertes"]/cfr.loc[validos,"casos"])
    calidad=pd.read_csv(R/"calidad_pais.csv")
    assert calidad.indice.between(0,100).all()
    f=pd.read_csv(R/"p5_curvas.csv",index_col=0)
    asign=pd.read_csv(R/"p5_asignaciones.csv",index_col=0).reindex(f.index)
    scores=pd.read_csv(R/"p5_siluetas.csv")
    k=int(scores.loc[scores.silueta.idxmax(),"k"])
    repetido=KMeans(n_clusters=k,random_state=42,n_init=10).fit_predict(f)
    assert adjusted_rand_score(repetido,asign.grupo)==1
    assert f.notna().all().all()
    bt=pd.read_csv(R/"p6_backtest.csv")
    assert len(bt)>=5 and (bt.evaluables+bt.excluidos==14).all()
    demo=pd.read_csv(R/"p6_demostracion.csv")
    assert len(demo)==14 and demo.fecha.is_unique
    assert (pd.to_datetime(demo.fecha)>pd.to_datetime(demo.fecha_corte)).all()
    alertas=json.loads((R/"p6_alertas.json").read_text(encoding="utf-8"))
    assert {a["ventana"] for a in alertas}=={14,28,42,100}
    for a in alertas:
        assert a["activaciones"]==len(a["detalle"])
        assert sum(x["activaciones"] for x in a["olas"].values())+len(a["falsas_alarmas"])+len(a["censuradas"])+len(a["alzas_menores_sin_ola_mayor"])==a["activaciones"]
    p7=json.loads((R/"p7_vacunacion.json").read_text(encoding="utf-8"))
    assert len(p7)==4 and all(len(p["spearman_por_lag"])==9 for p in p7)
    out={"estado":"ok","p1_chile":{"casos":int(c),"muertes":int(d)},
         "p2_regiones":len(reg),"p5_paises":len(f),"p5_k":k,
         "p5_repetibilidad_ari":1,"p6_cortes":len(bt),
         "p6_demo_dias_evaluables":int(demo.actual.notna().sum()),"p7_paises":len(p7)}
    (R/"validacion_fase2.json").write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps(out,indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
