"""Construye el DW en estrella (DuckDB) a partir de la capa limpia.

Modelo (grano: territorio canónico × día):

    dim_fecha       fecha (PK), año, mes, nombre_mes, trimestre, semana_iso,
                    día_semana, es_fin_de_semana
    dim_territorio  territorio_id (PK), territorio_key, nivel (pais /
                    region_estado / condado / especial), iso3, iso2,
                    pais_iso3 (país lógico para agregados), uid, población,
                    lat, long, claves_fusionadas (cuántas claves crudas
                    enrutaron a este territorio), match_uid
    fact_covid      territorio_id, fecha, confirmed/deaths/recovered/active
                    (acumulados), new_confirmed/new_deaths/new_recovered
                    (diferencias por primer reporte: NULL), retroceso_confirmed
                    / retroceso_deaths (baja del acumulado: se MARCA, no se
                    borra ni se convierte en 0), incident_rate,
                    case_fatality_ratio, etapa_esquema, clave_raw (linaje:
                    con fecha identifica archivo y fila de origen)
    vacunacion      iso3, fecha, métricas de vacunación OWID (`OWID_*` =
                    agregados regionales/mundiales, excluir de cruces por país)
    restricciones   respuesta de política OxCGRT (país-día 2020-01-01 a
                    2022-12-31): índices stringency/containment y medidas
                    C/H seleccionadas; Kosovo RKS→XKS homologado al cargar

Territorio canónico: las claves empatadas a la misma UID se fusionan
(`Taiwan` y `Taiwan*` quedan en una sola serie). Las `sin_match` conservan su
propia clave. Los países reales quedan con grano de país; Chile desde
2020-05-20 aparece por sus 16 regiones + `Unknown` (nivel region_estado).

Misma fecha, misma UID: en días de transición de nombre JHU publicó dos
filas del mismo territorio (`Aruba` y `Aruba, Netherlands`). El DW exige una
fila por territorio×día. Se conserva el grano, se aíslan métricas
contradictorias y se audita cada observación en v_linaje.

Vistas:

    v_nacional_acum  agregado por país lógico y día; si existen filas de
                     nivel país para ese día se usan ELLAS (no se suman las
                     subnacionales: doble conteo); si no, se suma lo
                     subnacional. Columna `granularidad` indica cuál.
    v_nacional_dia   v_nacional_acum + new_confirmed/new_deaths por país.
    vl_chile_regiones  detalle por región de Chile (pais_iso3 = 'CHL').

Uso:  python src/construir_dw.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

PARQUET = Path("data/clean/daily_reports.parquet")
TERRITORIOS = Path("data/clean/territorios.parquet")
OWID = Path("data/raw/owid_vaccinations.csv")
OXCGRT = Path("data/raw/oxcgrt_restricciones.csv")
DW = Path("data/dw/covid.duckdb")


def crear_esquema(con: duckdb.DuckDBPyConnection, parquet: Path, territorios: Path) -> None:
    con.execute("""
        CREATE OR REPLACE TABLE dim_territorio AS
        WITH r AS (
            SELECT DISTINCT
                CASE WHEN match_uid THEN clave_uid_resuelta ELSE clave_raw END AS territorio_key,
                clave_raw, nivel, iso3, iso2, pais_iso3, uid, population, lat, long, match_uid, estado_key, population_ref
            FROM read_parquet(?)
        )
        SELECT
            row_number() OVER (ORDER BY territorio_key) AS territorio_id,
            territorio_key,
            -- Regla DETERMINISTA de desempate. `any_value()` es no determinista
            -- en DuckDB: con claves fusionadas (p. ej. 'Saint Barthelemy, France'
            -- y 'Saint Barthelemy') elegia una fila u otra segun el plan de
            -- ejecucion, y dos builds del mismo codigo daban paises distintos
            -- (210 vs 208 en v_nacional_acum). Aqui se ordena de forma explicita:
            -- 1) la fila de nivel 'pais' (el territorio como pais en si mismo),
            -- 2) la fila que hizo match con la UID,
            -- 3) orden alfabetico de clave_raw como ultimo desempate.
            first(nivel      ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS nivel,
            first(iso3       ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS iso3,
            first(iso2       ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS iso2,
            first(pais_iso3  ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS pais_iso3,
            first(uid        ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS uid,
            first(population ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS population,
            first(lat        ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS lat,
            first(long       ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS long,
            first(estado_key ORDER BY (CASE WHEN nivel = 'pais' THEN 0 ELSE 1 END),
                                        (CASE WHEN match_uid THEN 0 ELSE 1 END), clave_raw) AS estado_key,
            max(population_ref) AS population_ref,
            bool_or(match_uid)    AS match_uid,
            count(*)              AS claves_fusionadas
        FROM r
        GROUP BY territorio_key
        ORDER BY territorio_key
    """, [str(territorios)])

    crear_jerarquia(con)

    con.execute("""
        CREATE OR REPLACE TABLE dim_fecha AS
        WITH rango AS (
            SELECT min(report_date) AS ini, max(report_date) AS fin
            FROM read_parquet(?)
        )
        SELECT
            d AS fecha,
            year(d) AS anio,
            month(d) AS mes,
            strftime(d, '%B') AS nombre_mes,
            quarter(d) AS trimestre,
            isodow(d) AS dia_iso,
            strftime(d, '%A') AS dia_semana,
            weekofyear(d) AS semana_iso,
            (isodow(d) IN (6, 7)) AS es_fin_de_semana
        FROM rango, generate_series(ini, fin, INTERVAL 1 DAY) AS t(d)
        ORDER BY d
    """, [str(parquet)])

    # Mapa clave_raw -> territorio_id (recalculado desde el mismo criterio de fusión).
    con.execute("""
        CREATE OR REPLACE TABLE mapa_clave AS
        WITH r AS (
            SELECT clave_raw,
                   CASE WHEN match_uid THEN clave_uid_resuelta ELSE clave_raw END AS territorio_key
            FROM read_parquet(?)
        )
        SELECT DISTINCT r.clave_raw, d.territorio_id
        FROM r JOIN dim_territorio d USING (territorio_key)
    """, [str(territorios)])

    # Preserve each observation, including ambiguous duplicates, for audit.
    con.execute("""
        CREATE OR REPLACE TABLE observacion_mapa AS
        SELECT m.territorio_id, r.report_date AS fecha,
               r.archivo_origen, r.fila_origen, r.sha256_origen,
               r.clave_raw, r.confirmed, r.deaths, r.recovered, r.active,
               r.incident_rate, r.case_fatality_ratio, r.etapa_esquema,
               r.errores_conversion, r.detalle_conversion
        FROM read_parquet(?) r LEFT JOIN mapa_clave m USING (clave_raw)
    """, [str(parquet)])
    if con.execute("SELECT count(*) FROM observacion_mapa WHERE territorio_id IS NULL").fetchone()[0]:
        raise ValueError("Observaciones sin correspondencia territorial")
    con.execute("""
        CREATE OR REPLACE TABLE grupos_observados AS
        SELECT territorio_id, fecha, count(*) AS n_fuentes,
               count(DISTINCT struct_pack(c := confirmed, d := deaths)) > 1 AS conflicto,
               count(DISTINCT struct_pack(r := recovered, a := active, i := incident_rate, f := case_fatality_ratio)) > 1 AS conflicto_secundario
        FROM observacion_mapa GROUP BY 1, 2
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_linaje AS
        SELECT o.*, g.n_fuentes, g.conflicto, g.conflicto_secundario
        FROM observacion_mapa o JOIN grupos_observados g USING (territorio_id, fecha)
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_incidencias_conversion AS
        SELECT archivo_origen, fila_origen, sha256_origen, fecha, clave_raw,
               errores_conversion, detalle_conversion
        FROM observacion_mapa WHERE errores_conversion>0
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_balance_filas AS
        SELECT CASE WHEN conflicto THEN 'cuarentena_metricas' 
                    WHEN conflicto_secundario THEN 'conflicto_secundario'
                    WHEN n_fuentes > 1 THEN 'consolidacion_coherente'
                    ELSE 'clave_simple' END AS tratamiento,
               count(*) AS claves, sum(n_fuentes) AS filas_origen,
               count(*) AS hechos, count(*) FILTER (WHERE conflicto) AS hechos_en_cuarentena,
               sum(n_fuentes - 1) AS diferencia
        FROM grupos_observados GROUP BY 1
    """)
    # Retain a logical fact row for the timeline and balance, but quarantine
    # contradictory metrics; the original observations remain in v_linaje.
    con.execute("""
        CREATE OR REPLACE TABLE fact_covid AS
        WITH marcado AS (
            SELECT o.*, g.n_fuentes, g.conflicto, g.conflicto_secundario,
                row_number() OVER (
                    PARTITION BY o.territorio_id, o.fecha
                    ORDER BY coalesce(o.confirmed, -1) DESC,
                             coalesce(o.deaths, -1) DESC,
                             o.clave_raw, o.archivo_origen, o.fila_origen
                ) AS rn
            FROM observacion_mapa o JOIN grupos_observados g USING (territorio_id, fecha)
        ), aceptados AS (
            SELECT * EXCLUDE (rn) REPLACE (
                CASE WHEN conflicto THEN NULL ELSE confirmed END AS confirmed,
                CASE WHEN conflicto THEN NULL ELSE deaths END AS deaths,
                CASE WHEN conflicto OR conflicto_secundario THEN NULL ELSE recovered END AS recovered,
                CASE WHEN conflicto OR conflicto_secundario THEN NULL ELSE active END AS active,
                CASE WHEN conflicto OR conflicto_secundario THEN NULL ELSE incident_rate END AS incident_rate,
                CASE WHEN conflicto OR conflicto_secundario THEN NULL ELSE case_fatality_ratio END AS case_fatality_ratio)
            FROM marcado WHERE rn=1
        ), anteriores AS (
            SELECT *,
                lag(fecha) OVER w AS fecha_anterior,
                lag(confirmed) OVER w AS confirmed_anterior,
                lag(deaths) OVER w AS deaths_anterior,
                lag(recovered) OVER w AS recovered_anterior
            FROM aceptados
            WINDOW w AS (PARTITION BY territorio_id ORDER BY fecha)
        )
        SELECT *,
            date_diff('day', fecha_anterior, fecha) AS dias_desde_anterior,
            confirmed - confirmed_anterior AS delta_confirmed,
            deaths - deaths_anterior AS delta_deaths,
            CASE WHEN date_diff('day', fecha_anterior, fecha) = 1
                 THEN confirmed - confirmed_anterior END AS new_confirmed,
            CASE WHEN date_diff('day', fecha_anterior, fecha) = 1
                 THEN deaths - deaths_anterior END AS new_deaths,
            CASE WHEN date_diff('day', fecha_anterior, fecha) = 1
                 THEN recovered - recovered_anterior END AS new_recovered,
            confirmed < confirmed_anterior AS retroceso_confirmed,
            deaths < deaths_anterior AS retroceso_deaths
        FROM anteriores
    """)


def crear_vacunacion(con: duckdb.DuckDBPyConnection, owid: Path) -> None:
    con.execute("""
        CREATE OR REPLACE TABLE vacunacion AS
        SELECT
            CASE WHEN iso_code IN ('OWID_KOS','RKS','XKX') THEN 'XKS' ELSE iso_code END AS iso3,
            CAST(date AS DATE) AS fecha,
            location,
            (iso_code LIKE 'OWID%' AND iso_code <> 'OWID_KOS') AS es_agregado,
            total_vaccinations, people_vaccinated, people_fully_vaccinated,
            total_boosters, daily_vaccinations_raw, daily_vaccinations,
            total_vaccinations_per_hundred, people_vaccinated_per_hundred,
            people_fully_vaccinated_per_hundred, total_boosters_per_hundred,
            daily_vaccinations_per_million, daily_people_vaccinated
        FROM read_csv_auto(?, header=true)
    """, [str(owid)])


def crear_restricciones(con: duckdb.DuckDBPyConnection, oxcgrt: Path) -> None:
    """Carga el panel país-día de política de Oxford OxCGRT.

    Kosovo: OxCGRT publica `RKS` y JHU usa `XKS`; se homologa para que el
    cruce por ISO3 funcione. El archivo nacional solo trae la jurisdicción
    `NAT_TOTAL` (se filtra por si acaso). Cobertura: 2020-01-01 a 2022-12-31.
    """
    con.execute("""
        CREATE OR REPLACE TABLE restricciones AS
        SELECT
            CASE WHEN CountryCode = 'RKS' THEN 'XKS' ELSE CountryCode END AS iso3,
            strptime(CAST(Date AS VARCHAR), '%Y%m%d')::DATE AS fecha,
            CountryName AS location,
            StringencyIndex_Average         AS stringency_index,
            GovernmentResponseIndex_Average AS government_response_index,
            ContainmentHealthIndex_Average  AS containment_health_index,
            EconomicSupportIndex            AS economic_support_index,
            "C1M_School closing"                    AS c1_cierre_escuelas,
            "C2M_Workplace closing"                 AS c2_cierre_trabajo,
            "C3M_Cancel public events"              AS c3_eventos,
            "C4M_Restrictions on gatherings"        AS c4_reuniones,
            "C5M_Close public transport"            AS c5_transporte,
            "C6M_Stay at home requirements"         AS c6_quedarse_en_casa,
            "C7M_Restrictions on internal movement" AS c7_movilidad_interna,
            "C8EV_International travel controls"    AS c8_viajes_internacionales,
            "H6M_Facial Coverings"                  AS h6_mascarillas
        FROM read_csv_auto(?, header=true)
        WHERE Jurisdiction = 'NAT_TOTAL'
    """, [str(oxcgrt)])


def crear_jerarquia(con: duckdb.DuckDBPyConnection) -> None:
    """Only link observed, unambiguous parents in the same ISO domain."""
    con.execute("ALTER TABLE dim_territorio ADD COLUMN padre_id BIGINT")
    con.execute("""
        WITH regiones AS (
            SELECT pais_iso3, estado_key, min(territorio_id) AS id
            FROM dim_territorio
            WHERE nivel='region_estado' AND estado_key IS NOT NULL
            GROUP BY 1,2 HAVING count(*)=1
        )
        UPDATE dim_territorio AS d SET padre_id=r.id
        FROM regiones r
        WHERE d.nivel='condado' AND d.estado_key=r.estado_key
          AND d.pais_iso3=r.pais_iso3
    """)
    con.execute("""
        WITH paises AS (
            SELECT pais_iso3, min(territorio_id) AS id
            FROM dim_territorio WHERE nivel='pais' AND pais_iso3 IS NOT NULL
            GROUP BY 1 HAVING count(*)=1
        )
        UPDATE dim_territorio AS d SET padre_id=p.id
        FROM paises p
        WHERE d.nivel IN ('region_estado','condado') AND d.padre_id IS NULL
          AND d.pais_iso3=p.pais_iso3
    """)


def crear_vistas(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        CREATE OR REPLACE VIEW v_rollup_territorial AS
        SELECT f.territorio_id, f.fecha, t.pais_iso3, t.nivel,
               f.confirmed, f.deaths, f.recovered, f.conflicto,
               CASE WHEN t.nivel <> 'pais' AND n.pais_iso3 IS NOT NULL
                         THEN false
                    WHEN t.nivel = 'condado' AND p.territorio_id IS NOT NULL
                         THEN false
                    ELSE true END AS incluido
        FROM fact_covid f
        JOIN dim_territorio t USING (territorio_id)
        LEFT JOIN fact_covid p ON p.territorio_id=t.padre_id AND p.fecha=f.fecha
        LEFT JOIN (
            SELECT DISTINCT d.pais_iso3, a.fecha
            FROM fact_covid a JOIN dim_territorio d USING (territorio_id)
            WHERE d.nivel='pais' AND d.pais_iso3 IS NOT NULL
        ) n ON n.pais_iso3=t.pais_iso3 AND n.fecha=f.fecha
        WHERE t.pais_iso3 IS NOT NULL
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_nacional_acum AS
        WITH ref AS (
            SELECT pais_iso3,
                   coalesce(max(population_ref),
                            max(CASE WHEN nivel='pais' AND population>0 THEN population END)) AS poblacion_ref
            FROM dim_territorio
            WHERE pais_iso3 IS NOT NULL GROUP BY 1
        ), x AS (
            SELECT pais_iso3, fecha,
                CASE WHEN count(confirmed)=count(*) AND count(*) FILTER (WHERE nivel='pais')<=1
                     THEN sum(confirmed) END AS confirmed,
                CASE WHEN count(deaths)=count(*) AND count(*) FILTER (WHERE nivel='pais')<=1
                     THEN sum(deaths) END AS deaths,
                CASE WHEN count(recovered)=count(*) AND count(*) FILTER (WHERE nivel='pais')<=1
                     THEN sum(recovered) END AS recovered,
                CASE WHEN count(*) FILTER (WHERE nivel='pais')>0
                     THEN 'nacional' ELSE 'subnacional_sumada' END AS granularidad,
                count(*) AS territorios_incluidos,
                count(*) FILTER (WHERE conflicto) AS conflictos_incluidos,
                count(*) FILTER (WHERE nivel='pais')>1 AS multiples_nacionales
            FROM v_rollup_territorial WHERE incluido GROUP BY 1,2
        )
        SELECT x.pais_iso3, x.fecha, x.confirmed, x.deaths, x.recovered,
               r.poblacion_ref AS poblacion, x.granularidad,
               x.territorios_incluidos, x.conflictos_incluidos, x.multiples_nacionales
        FROM x JOIN ref r USING (pais_iso3)
    """)
    con.execute("""
        CREATE OR REPLACE VIEW v_nacional_dia AS
        SELECT pais_iso3, fecha, confirmed, deaths, recovered, poblacion, granularidad,
               territorios_incluidos, conflictos_incluidos, multiples_nacionales,
               date_diff('day', lag(fecha) OVER w, fecha) AS dias_desde_anterior,
               confirmed - lag(confirmed) OVER w AS delta_confirmed,
               deaths - lag(deaths) OVER w AS delta_deaths,
               CASE WHEN date_diff('day', lag(fecha) OVER w, fecha)=1 THEN confirmed - lag(confirmed) OVER w END AS new_confirmed,
               CASE WHEN date_diff('day', lag(fecha) OVER w, fecha)=1 THEN deaths - lag(deaths) OVER w END AS new_deaths
        FROM v_nacional_acum
        WINDOW w AS (PARTITION BY pais_iso3 ORDER BY fecha)
    """)
    con.execute("""
        CREATE OR REPLACE VIEW vl_chile_regiones AS
        SELECT t.territorio_key AS region, f.fecha, f.confirmed, f.deaths,
               f.recovered, f.active, f.new_confirmed, f.new_deaths,
               f.retroceso_confirmed, f.retroceso_deaths,
               t.population, t.lat, t.long
        FROM fact_covid f JOIN dim_territorio t USING (territorio_id)
        WHERE t.pais_iso3 = 'CHL' AND t.nivel <> 'pais'
    """)


def controles(con: duckdb.DuckDBPyConnection, parquet: Path = PARQUET) -> None:
    print("== Controles del DW ==")
    for nombre in ["dim_fecha", "dim_territorio", "fact_covid", "vacunacion", "restricciones"]:
        n = con.execute(f"SELECT count(*) FROM {nombre}").fetchone()[0]
        print(f"  {nombre:15} {n:>12,} filas")
    r_paises = con.execute("SELECT count(DISTINCT iso3) FROM restricciones").fetchone()[0]
    r_cruz = con.execute(
        "SELECT count(DISTINCT r.iso3) FROM restricciones r JOIN "
        "(SELECT DISTINCT pais_iso3 FROM dim_territorio WHERE pais_iso3 IS NOT NULL) t "
        "ON t.pais_iso3 = r.iso3").fetchone()[0]
    print(f"  restricciones: {r_paises} países OxCGRT; {r_cruz} cruzan con el DW")
    dup = con.execute(
        "SELECT count(*) FROM (SELECT territorio_id, fecha FROM fact_covid "
        "GROUP BY 1, 2 HAVING count(*) > 1)").fetchone()[0]
    filas_fact = con.execute("SELECT count(*) FROM fact_covid").fetchone()[0]
    filas_fuente = con.execute(
        "SELECT count(*) FROM read_parquet(?)", [str(parquet)]).fetchone()[0]
    fusionadas = filas_fuente - filas_fact
    print(f"  duplicados (territorio, fecha): {dup}"
          f"  ({fusionadas} filas fusionadas por misma fecha/territorio,"
          f" se preserva el linaje; métricas contradictorias en cuarentena)")
    huerfanos = con.execute(
        "SELECT count(*) FROM fact_covid f LEFT JOIN dim_fecha d USING (fecha) "
        "WHERE d.fecha IS NULL").fetchone()[0]
    print(f"  duplicados (territorio, fecha): {dup}")
    print(f"  fechas sin dim_fecha:           {huerfanos}")
    from validar_dw import validar_dw
    validar_dw(con, parquet)
    print(con.execute("SELECT * FROM v_balance_filas ORDER BY tratamiento").df().to_string(index=False))
    retro_c = con.execute("SELECT count(*) FROM fact_covid WHERE retroceso_confirmed").fetchone()[0]
    retro_d = con.execute("SELECT count(*) FROM fact_covid WHERE retroceso_deaths").fetchone()[0]
    terr_retro = con.execute(
        "SELECT count(DISTINCT territorio_id) FROM fact_covid "
        "WHERE retroceso_confirmed OR retroceso_deaths").fetchone()[0]
    print(f"  retrocesos de acumulado: confirmed={retro_c}, deaths={retro_d} "
          f"(en {terr_retro} territorios)")
    rango = con.execute("SELECT min(fecha), max(fecha) FROM fact_covid").fetchone()
    print(f"  rango fechas: {rango[0]} a {rango[1]}")
    print("\n  Ejemplo nacional (Chile, últimas 3 filas):")
    print(con.execute(
        "SELECT * FROM v_nacional_dia WHERE pais_iso3='CHL' ORDER BY fecha DESC LIMIT 3"
    ).df().to_string(index=False))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, default=PARQUET)
    parser.add_argument("--territorios", type=Path, default=TERRITORIOS)
    parser.add_argument("--owid", type=Path, default=OWID)
    parser.add_argument("--oxcgrt", type=Path, default=OXCGRT)
    parser.add_argument("--dw", type=Path, default=DW)
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for ruta in (args.parquet, args.territorios, args.owid, args.oxcgrt):
        if not ruta.exists():
            print(f"Falta el insumo: {ruta}", file=sys.stderr)
            return 1

    args.dw.parent.mkdir(parents=True, exist_ok=True)
    temporal = args.dw.with_suffix(".tmp.duckdb")
    temporal.unlink(missing_ok=True)
    try:
        with duckdb.connect(str(temporal)) as con:
            crear_esquema(con, args.parquet, args.territorios)
            crear_vacunacion(con, args.owid)
            crear_restricciones(con, args.oxcgrt)
            crear_vistas(con)
            controles(con, args.parquet)
            con.execute("CHECKPOINT")
        temporal.replace(args.dw)
    finally:
        temporal.unlink(missing_ok=True)
    print(f"\nDW escrito en {args.dw}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
