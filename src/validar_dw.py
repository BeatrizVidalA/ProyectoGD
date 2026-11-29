"""Validaciones estructurales del DW; las anomalías históricas no bloquean."""
from pathlib import Path


def validar_dw(con, parquet):
    def cero(nombre, sql, params=None):
        n = con.execute(sql, params or []).fetchone()[0]
        if n != 0:
            raise ValueError(f"{nombre}: {n} violaciones")
        print(f"OK: {nombre}")

    cero("balance de observaciones",
         "SELECT (SELECT count(*) FROM read_parquet(?)) - (SELECT count(*) FROM observacion_mapa)", [str(parquet)])
    cero("identidad de origen única",
         "SELECT count(*) FROM (SELECT archivo_origen, fila_origen FROM observacion_mapa GROUP BY 1,2 HAVING count(*)<>1)")
    cero("linaje completo",
         "SELECT count(*) FROM observacion_mapa WHERE archivo_origen IS NULL OR fila_origen IS NULL OR sha256_origen IS NULL OR length(sha256_origen)<>64")
    cero("balance hechos y grupos",
         "SELECT (SELECT count(*) FROM observacion_mapa)-(SELECT count(*) FROM fact_covid)-(SELECT coalesce(sum(n_fuentes-1),0) FROM grupos_observados)")
    for tabla, clave in [("fact_covid","territorio_id, fecha"), ("dim_fecha","fecha"),
                        ("dim_territorio","territorio_id"), ("mapa_clave","clave_raw"),
                        ("vacunacion","iso3, fecha"), ("restricciones","iso3, fecha")]:
        cero(f"unicidad {tabla}", f"SELECT count(*) FROM (SELECT {clave} FROM {tabla} GROUP BY {clave} HAVING count(*)>1)")
    cero("territorios huérfanos", "SELECT count(*) FROM fact_covid f ANTI JOIN dim_territorio d USING(territorio_id)")
    cero("fechas huérfanas", "SELECT count(*) FROM fact_covid f ANTI JOIN dim_fecha d USING(fecha)")
    cero("calendario completo", "SELECT count(*) FROM dim_fecha d ANTI JOIN (SELECT DISTINCT fecha FROM observacion_mapa) o USING(fecha)")
    for tabla in ("fact_covid", "v_nacional_dia"):
        cero(f"incrementos sin día consecutivo {tabla}", f"""SELECT count(*) FROM {tabla}
            WHERE dias_desde_anterior IS DISTINCT FROM 1
            AND (new_confirmed IS NOT NULL OR new_deaths IS NOT NULL)""")
        cero(f"deltas diarios coherentes {tabla}", f"""SELECT count(*) FROM {tabla}
            WHERE dias_desde_anterior=1 AND (new_confirmed IS DISTINCT FROM delta_confirmed
            OR new_deaths IS DISTINCT FROM delta_deaths)""")
    cero("observaciones sin mapeo", "SELECT count(*) FROM observacion_mapa WHERE territorio_id IS NULL")
    cero("padres existentes", """SELECT count(*) FROM dim_territorio d
         LEFT JOIN dim_territorio p ON d.padre_id=p.territorio_id
         WHERE d.padre_id IS NOT NULL AND p.territorio_id IS NULL""")
    cero("padres del mismo dominio y nivel superior", """SELECT count(*) FROM dim_territorio d
         JOIN dim_territorio p ON d.padre_id=p.territorio_id
         WHERE d.pais_iso3 IS DISTINCT FROM p.pais_iso3
            OR NOT ((d.nivel='condado' AND p.nivel IN ('region_estado','pais'))
                    OR (d.nivel='region_estado' AND p.nivel='pais'))""")
    cero("rollup sin subtotal y descendiente simultáneos", """SELECT count(*)
         FROM v_rollup_territorial h JOIN dim_territorio d ON h.territorio_id=d.territorio_id
         JOIN v_rollup_territorial p ON p.territorio_id=d.padre_id AND p.fecha=h.fecha
         WHERE h.incluido AND p.incluido""")
    cero("rollup nacional sin subnacionales simultáneos", """SELECT count(*) FROM
         (SELECT pais_iso3, fecha FROM v_rollup_territorial WHERE incluido GROUP BY 1,2
          HAVING count(*) FILTER (WHERE nivel='pais')>0
             AND count(*) FILTER (WHERE nivel<>'pais')>0)""")
    cero("grano país-día", """SELECT count(*) FROM
         (SELECT pais_iso3, fecha FROM v_nacional_acum GROUP BY 1,2 HAVING count(*)>1)""")
    cero("población de referencia positiva", "SELECT count(*) FROM v_nacional_acum WHERE poblacion<=0")



if __name__ == "__main__":
    import argparse
    import duckdb
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dw", type=Path, default=Path("data/dw/covid.duckdb"))
    p.add_argument("--parquet", type=Path, default=Path("data/clean/daily_reports.parquet"))
    args = p.parse_args()
    with duckdb.connect(str(args.dw), read_only=True) as con:
        validar_dw(con, args.parquet)
