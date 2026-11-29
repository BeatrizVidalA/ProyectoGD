"""Genera evidencia de fase 1 para una carga histórica completa."""
from pathlib import Path
import argparse
import json
import duckdb

from validar_dw import validar_dw

BASE_FILAS = 4_287_473
BASE_FECHAS = 1143
BASE_CHILE = {"2020-06-30": (279393, 5688), "2023-03-09": (5192286, 64273)}


def verificar(con, parquet):
    validar_dw(con, parquet)

    def filas(sql, params=None):
        cursor = con.execute(sql, params or [])
        columnas = [d[0] for d in cursor.description]
        return [dict(zip(columnas, r)) for r in cursor.fetchall()]

    origen = filas("""SELECT count(*) filas, count(DISTINCT archivo_origen) archivos,
        count(DISTINCT fecha) fechas, count(DISTINCT etapa_esquema) esquemas,
        min(fecha) inicio, max(fecha) fin,
        count(DISTINCT clave_raw) claves_raw
        FROM observacion_mapa""")[0]
    balance = filas("SELECT * FROM v_balance_filas ORDER BY tratamiento")
    chile = filas("""SELECT fecha, confirmed, deaths, poblacion, granularidad,
        territorios_incluidos, conflictos_incluidos
        FROM v_nacional_acum WHERE pais_iso3='CHL'
        AND fecha IN (DATE '2020-05-19', DATE '2020-05-20', DATE '2020-06-30', DATE '2023-03-09')
        ORDER BY fecha""")
    for c in chile:
        referencia = BASE_CHILE.get(str(c["fecha"])[:10])
        if referencia:
            c["referencia_main"] = dict(confirmed=referencia[0], deaths=referencia[1])
            c["delta_confirmed"] = None if c["confirmed"] is None else c["confirmed"]-referencia[0]
            c["delta_deaths"] = None if c["deaths"] is None else c["deaths"]-referencia[1]
    cobertura = filas("""WITH p AS (SELECT DISTINCT pais_iso3 FROM v_nacional_acum)
        SELECT count(*) paises,
        count(*) FILTER(WHERE EXISTS(SELECT 1 FROM vacunacion v WHERE v.iso3=p.pais_iso3)) owid,
        count(*) FILTER(WHERE EXISTS(SELECT 1 FROM restricciones r WHERE r.iso3=p.pais_iso3)) oxcgrt
        FROM p""")[0]
    geo = filas("""SELECT nivel,count(*) territorios,count(padre_id) con_padre,
        count(*) FILTER(WHERE population IS NULL) sin_poblacion
        FROM dim_territorio GROUP BY 1 ORDER BY 1""")
    multiples = filas("""SELECT v.pais_iso3, count(DISTINCT v.fecha) AS dias,
        list(DISTINCT t.territorio_key ORDER BY t.territorio_key) AS claves
        FROM v_rollup_territorial v JOIN dim_territorio t USING(territorio_id)
        JOIN v_nacional_acum n ON n.pais_iso3=v.pais_iso3 AND n.fecha=v.fecha
        WHERE n.multiples_nacionales AND v.incluido GROUP BY 1 ORDER BY 2 DESC""")
    calendario = (origen["archivos"]==BASE_FECHAS and origen["fechas"]==BASE_FECHAS
                   and str(origen["inicio"])[:10]=="2020-01-22"
                   and str(origen["fin"])[:10]=="2023-03-09"
                   and origen["esquemas"]==5)
    # El conteo de la línea base no sustituye el balance de la carga efectiva.
    # Una diferencia queda explícita para reconciliar, no se inventan filas.
    return {"controles_estructurales": "ok", "calendario_historico_ok": calendario,
            "origen": origen, "diferencia_filas_vs_base": origen["filas"]-BASE_FILAS,
            "hechos": con.execute("SELECT count(*) FROM fact_covid").fetchone()[0],
            "territorios": con.execute("SELECT count(*) FROM dim_territorio").fetchone()[0],
            "balance": balance, "jerarquia": geo, "chile": chile,
            "cobertura_externa": cobertura, "detalle_multiples_nacionales": multiples,
            "paises_dia_multiples_nacionales": con.execute(
                "SELECT count(*) FROM v_nacional_acum WHERE multiples_nacionales").fetchone()[0],
            "paises_dia_sin_denominador": con.execute(
                "SELECT count(*) FROM v_nacional_acum WHERE poblacion IS NULL").fetchone()[0]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dw", type=Path, default=Path("data/dw/covid.duckdb"))
    p.add_argument("--parquet", type=Path, default=Path("data/clean/daily_reports.parquet"))
    p.add_argument("--salida", type=Path, default=Path("reports/validacion_fase1.json"))
    a = p.parse_args()
    with duckdb.connect(str(a.dw), read_only=True) as con:
        evidencia = verificar(con, a.parquet)
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    a.salida.write_text(json.dumps(evidencia, default=str, indent=2, ensure_ascii=False), encoding="utf-8")
    print(a.salida.read_text(encoding="utf-8"))
    return 0 if evidencia["calendario_historico_ok"] and evidencia["paises_dia_multiples_nacionales"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
