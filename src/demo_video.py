"""Demostración para el video: Chile o Biobío, corte reproducible, sin editar el DW.

Uso: python src/demo_video.py --territorio CHL --fecha-corte 2022-01-15
"""
from __future__ import annotations
import argparse
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import duckdb
import pandas as pd
import modelos
from modelos import alerta, pronosticar, comparar_pronostico, _metricas


def verificar_fuga_real(territorio, corte):
    """Copia sólo la serie elegida a un DW temporal; altera el futuro, no la fuente."""
    with tempfile.TemporaryDirectory() as d:
        copia=Path(d)/"prueba.duckdb"
        with modelos._conexion(modelos.DW) as origen, duckdb.connect(str(copia)) as destino:
            if territorio=="CHL":
                datos=origen.execute("SELECT * FROM v_nacional_dia WHERE pais_iso3='CHL'").df()
                tabla="v_nacional_dia"
                destino.register("entrada",datos)
                destino.execute("CREATE TABLE v_nacional_dia AS SELECT * FROM entrada")
            else:
                dim=origen.execute("SELECT * FROM dim_territorio WHERE territorio_key=?",[territorio]).df()
                hechos=origen.execute("""SELECT f.* FROM fact_covid f JOIN dim_territorio t USING(territorio_id)
                                         WHERE t.territorio_key=?""",[territorio]).df()
                destino.register("dim",dim)
                destino.register("hechos",hechos)
                destino.execute("CREATE TABLE dim_territorio AS SELECT * FROM dim")
                destino.execute("CREATE TABLE fact_covid AS SELECT * FROM hechos")
                tabla="fact_covid"
        esperado=pronosticar(territorio,corte,14)
        e=alerta(territorio,corte)
        with patch("modelos._conexion",side_effect=lambda _:duckdb.connect(str(copia),read_only=True)):
            antes=pronosticar(territorio,corte,14)
            pd.testing.assert_frame_equal(esperado,antes)
            assert e==alerta(territorio,corte)
        with duckdb.connect(str(copia)) as con:
            n=con.execute(f"SELECT count(*) FROM {tabla} WHERE fecha>?",[corte]).fetchone()[0]
            if n==0: raise ValueError("El caso de prueba debe tener datos posteriores al corte")
            # Alteración deliberada y grande en una copia temporal.
            con.execute(f"UPDATE {tabla} SET confirmed=coalesce(confirmed,0)+9999999 WHERE fecha>?",[corte])
        with patch("modelos._conexion",side_effect=lambda _:duckdb.connect(str(copia),read_only=True)):
            despues=pronosticar(territorio,corte,14)
            pd.testing.assert_frame_equal(antes,despues)
            assert e==alerta(territorio,corte)
        return {"estado":"ok","filas_futuras_modificadas":n,"pronostico_identico":True,"alerta_identica":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--territorio",choices=["CHL","Biobio, Chile"],default="CHL")
    p.add_argument("--fecha-corte",default="2022-01-15")
    p.add_argument("--salida",type=Path,default=Path("reports/demo_video.json"))
    a=p.parse_args()
    corte=pd.Timestamp(a.fecha_corte).normalize()
    print(f"alerta({a.territorio!r}, {a.fecha_corte!r})")
    estado=alerta(a.territorio,corte)
    print(json.dumps(estado,ensure_ascii=False,indent=2))
    print(f"pronosticar({a.territorio!r}, {a.fecha_corte!r}, 14)")
    fc=pronosticar(a.territorio,corte,14)
    print(fc[["fecha","base_ma7","holt","estado_holt"]].to_string(index=False))
    real=comparar_pronostico(a.territorio,corte,14)
    print("Comparación posterior (sólo evaluación):")
    print(real[["fecha","actual","base_ma7","holt"]].to_string(index=False))
    fuga=verificar_fuga_real(a.territorio,corte)
    out={"territorio":a.territorio,"corte":str(corte.date()),"alerta":estado,
         "base":_metricas(real.actual,real.base_ma7),"holt":_metricas(real.actual,real.holt),
         "estado_holt":fc.estado_holt.iloc[0],"n_entrenamiento":int(fc.n_entrenamiento.iloc[0]),
         "n_imputados":int(fc.n_imputados.iloc[0]),"no_fuga":fuga}
    a.salida.parent.mkdir(parents=True,exist_ok=True)
    a.salida.write_text(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print(json.dumps(out,ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
