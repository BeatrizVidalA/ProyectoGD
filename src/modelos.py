"""R5 — Modelos, pronóstico y alerta temprana (usados también por el tablero).

Contrato para el desafío en vivo del Comité:

    pronosticar(territorio, fecha_corte, horizonte=14)
    alerta(territorio, fecha)

`territorio` es un `pais_iso3` (p. ej. `"CHL"`) o una `territorio_key` del
DW (p. ej. `"Metropolitana, Chile"`). Ambas funciones SOLO usan datos
anteriores o iguales a la fecha pedida — nunca posteriores.

Decisiones documentadas:

- La serie de nuevos casos usada en ajuste y predicción usa
  `max(new_confirmed, 0)` (los retrocesos por corrección no son "casos
  negativos") y EXCLUYE los días de corrección masiva listados en
  `DIAS_CORRECCION` (2022-05-23: 1,1 M de casos retirados a nivel global;
  Chile 2022-03-21 y Perú 2021-06-02: artefactos de transición con total
  nacional casi conservado; Colombia 2020-11-02 idem). Esos días siguen en
  las cifras acumuladas y en las tasas reportadas; solo se apartan del
  ajuste y de la evaluación para no envenenar el modelo.
- Modelo base: promedio de la media móvil de 7 días, proyectado plano.
- Segundo modelo: Holt (suavizamiento exponencial con tendencia amortiguada)
  vía statsmodels.
- MAPE con denominador `max(actual, 1)` para no dividir por cero.
- `alerta(territorio, fecha)`: variación semanal de la incidencia =
  MA7(new_confirmed) / MA7 de 7 días antes − 1. Activa si ≥ `UMBRAL` (0,30)
  y la incidencia MA7 ≥ `PISO` casos/100.000/día. Evaluada en la historia
  de Chile; la evaluación operativa (anticipación y falsas alarmas) está en
  `evaluar_alerta()` y se reporta en el informe.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from metricas import diario, ma7, tasa

DW = Path("data/dw/covid.duckdb")

DIAS_CORRECCION = pd.to_datetime(["2022-05-23"])
DIAS_CORRECCION_PAIS: dict[str, list[pd.Timestamp]] = {
    # Colombia 2020-11-02: corrección de un día (−302.844 casos; el total
    # nacional se conservó porque las regiones absorbieron el ajuste).
    # Perú 2021-06-02: misma clase (+115.600 en fila «Unknown, Peru»; total conservado).
    # Chile 2022-03-21: +11.447 fallecidos por revisión del registro (sí se
    # sumó al total nacional; se excluye del ajuste y de la CFR).
    # Chile 2020-06-17: +36.179 casos rezagados insertados en un día (el «ajuste del 17 de junio»).
    # Chile 2020-07-17: +1.057 fallecidos en un día (misma clase de inserción).
    "COL": [pd.Timestamp("2020-11-02")],
    "PER": [pd.Timestamp("2021-06-02")],
    "CHL": [pd.Timestamp("2020-06-17"), pd.Timestamp("2020-07-17"),
            pd.Timestamp("2022-03-21")],
}
UMBRAL = 0.30
PISO_100K = 6.0


class SerieNoDisponible(LookupError):
    pass


def _conexion(dw: Path) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(dw), read_only=True)


def _clave(territorio: str) -> tuple[str, str]:
    """Devuelve ('pais', iso3) o ('region', territorio_key)."""
    territorio = territorio.strip()
    if len(territorio) == 3 and territorio.upper() == territorio:
        return "pais", territorio
    return "region", territorio


def serie_diaria(territorio: str, dw: Path = DW, hasta: pd.Timestamp | None = None) -> pd.DataFrame:
    """Serie diaria (casos, fallecidos, población) SOLO hasta `hasta` (incluida)."""
    tipo, clave = _clave(territorio)
    filtro_fecha = "AND fecha <= ?" if hasta is not None else ""
    params = [clave] + ([hasta] if hasta is not None else [])
    with _conexion(dw) as con:
        if tipo == "pais":
            df = con.execute(f"""
                SELECT fecha, confirmed, deaths, poblacion, 'pais' AS granularidad
                FROM v_nacional_dia WHERE pais_iso3 = ? {filtro_fecha} ORDER BY fecha
            """, params).df()
        else:
            df = con.execute(f"""
                SELECT f.fecha, f.confirmed, f.deaths, t.population AS poblacion,
                       'region' AS granularidad
                FROM fact_covid f JOIN dim_territorio t USING (territorio_id)
                WHERE t.territorio_key = ? {filtro_fecha} ORDER BY f.fecha
            """, params).df()
            if df.empty:
                df = con.execute(f"""
                    SELECT f.fecha, f.confirmed, f.deaths, t.population AS poblacion,
                           'region' AS granularidad
                    FROM fact_covid f JOIN dim_territorio t USING (territorio_id)
                    WHERE replace(t.territorio_key, ' ', '') = replace(?, ' ', '')
                      {filtro_fecha} ORDER BY f.fecha
                """, params).df()
    if df.empty:
        raise SerieNoDisponible(f"No hay serie para {territorio!r}")
    df["fecha"] = pd.to_datetime(df["fecha"])
    df = df.set_index("fecha").asfreq("D")
    return df


def nuevos_limpios(df: pd.DataFrame, territorio: str) -> pd.Series:
    return diario(df, territorio)


def _metricas(actual, predicho):
    a, f = np.asarray(actual, float), np.asarray(predicho, float)
    validos = np.isfinite(a) & np.isfinite(f)
    a, f = a[validos], f[validos]
    return {"mae": round(float(np.mean(np.abs(a-f))),2) if len(a) else None,
            "mape": round(float(100*np.mean(np.abs(a-f)/np.maximum(a,1))),2) if len(a) else None,
            "n": int(len(a))}


def pronosticar(territorio: str, fecha_corte, horizonte: int = 14) -> pd.DataFrame:
    """Ajuste hasta corte inclusive. Banda residual descriptiva, no IC calibrado."""
    if not isinstance(horizonte, int) or not 1 <= horizonte <= 366:
        raise ValueError("Horizonte entero entre 1 y 366")
    corte = pd.Timestamp(fecha_corte).normalize()
    df = serie_diaria(territorio, hasta=corte).loc[:corte]
    n = nuevos_limpios(df, territorio).reindex(pd.date_range(df.index.min(),corte))
    if n.tail(7).count()<4 or n.count()<28:
        raise SerieNoDisponible("Datos insuficientes: 28 días válidos y 4 de los últimos 7")
    base = float(n.tail(7).mean())
    # Imputación solo dentro del entrenamiento; no rellenar la verdad futura.
    n_fit = n.loc[n.first_valid_index():].interpolate(limit_area="inside",limit=3).ffill(limit=3)
    # Conservar el segmento continuo final; excluir bloques de ausencia prolongada.
    if n_fit.isna().any():
        n_fit = n_fit.loc[n_fit.index > n_fit[n_fit.isna()].index[-1]]
    n_fit = n_fit.asfreq("D")
    base_pred = np.full(horizonte,base)
    estado = "holt"
    resid_std = np.nan
    holt_pred = base_pred.copy()
    if len(n_fit)>=28:
        try:
            modelo = ExponentialSmoothing(n_fit,trend="add",damped_trend=True,
                        seasonal=None,initialization_method="estimated").fit(optimized=True)
            holt_pred = np.asarray(modelo.forecast(horizonte),float)
            resid_std = float(np.std(modelo.resid))
            if not np.isfinite(holt_pred).all() or not np.isfinite(resid_std):
                raise ValueError("Resultado no finito")
        except (ValueError, RuntimeError, ArithmeticError, np.linalg.LinAlgError) as e:
            estado = "fallback_base: " + type(e).__name__
            holt_pred = base_pred.copy()
            resid_std = np.nan
    else:
        estado = "fallback_base: tramo continuo insuficiente"
    holt_pred = np.clip(holt_pred,0,None)
    out = pd.DataFrame({"fecha":pd.date_range(corte+pd.Timedelta(days=1),periods=horizonte),
            "base_ma7":base_pred.round(2),"holt":holt_pred.round(2),
            "limite_inferior":np.maximum(holt_pred-1.282*resid_std,0).round(2),
            "limite_superior":(holt_pred+1.282*resid_std).round(2),
            "estado_holt":estado,"n_entrenamiento":len(n_fit),
            "n_imputados":int(n.loc[n_fit.index].isna().sum()),
            "fecha_corte":corte})
    return out


def _estado_alerta(df, territorio):
    n = nuevos_limpios(df, territorio)
    m = ma7(n)
    prev = m.shift(7)
    var = m / prev.where(prev>0) - 1
    pob = df["poblacion"].reindex(m.index).ffill()
    inc = 1e5*m/pob.where(pob>0)
    evaluable = var.notna() & inc.notna() & np.isfinite(var) & np.isfinite(inc)
    activa = evaluable & (var>=UMBRAL) & (inc>=PISO_100K)
    return pd.DataFrame({"ma7":m,"variacion":var,"incidencia":inc,
                         "evaluable":evaluable,"activa":activa})


def alerta(territorio: str, fecha) -> dict:
    fecha = pd.Timestamp(fecha).normalize()
    df = serie_diaria(territorio,hasta=fecha).loc[:fecha]
    df = df.reindex(pd.date_range(df.index.min(),fecha))
    x = _estado_alerta(df,territorio).iloc[-1]
    ok = bool(x.evaluable)
    return {"territorio":territorio,"fecha":fecha.date().isoformat(),
            "activa":bool(x.activa),"evaluable":ok,
            "estado":"activa" if x.activa else ("inactiva" if ok else "no_evaluable"),
            "variacion_semanal":round(float(x.variacion),3) if ok else None,
            "incidencia_ma7_por_100k":round(float(x.incidencia),2) if ok else None,
            "umbral_variacion":UMBRAL,"piso_incidencia_por_100k":PISO_100K}


def comparar_pronostico(territorio, corte, horizonte=14):
    fc = pronosticar(territorio,corte,horizonte)
    real = serie_diaria(territorio,hasta=pd.Timestamp(corte)+pd.Timedelta(days=horizonte))
    n = nuevos_limpios(real,territorio)
    return fc.set_index("fecha").join(n.rename("actual")).reset_index()


def backtest(territorio: str, cortes: list[str], horizonte: int = 14) -> pd.DataFrame:
    filas=[]
    for corte in cortes:
        try:
            fc=comparar_pronostico(territorio,corte,horizonte)
            filas.append({"corte":corte,"horizonte":horizonte,
                "evaluables":int(fc.actual.notna().sum()),"excluidos":int(fc.actual.isna().sum()),
                "estado_holt":fc.estado_holt.iloc[0],
                "n_imputados":int(fc.n_imputados.iloc[0]),
                **{f"base_{k}":v for k,v in _metricas(fc.actual,fc.base_ma7).items()},
                **{f"holt_{k}":v for k,v in _metricas(fc.actual,fc.holt).items()}})
        except SerieNoDisponible as e:
            filas.append({"corte":corte,"horizonte":horizonte,"evaluables":0,
                          "excluidos":horizonte,"estado_holt":str(e)})
    return pd.DataFrame(filas)


def evaluar_alerta(territorio: str, olas_fechas: list[str],
                   ventana_deteccion: int=28, ventana_falsa: int|None=None,
                   alza_falsa: float=0.40) -> dict:
    """Asociación retrospectiva a picos; ventana simétrica y censura al final."""
    df=serie_diaria(territorio,hasta=pd.Timestamp("2023-03-09"))
    e=_estado_alerta(df,territorio)
    m=e.ma7
    disparos=list(e.index[e.activa & ~e.activa.shift(fill_value=False)])
    olas=sorted(pd.Timestamp(o) for o in olas_fechas)
    ventana=ventana_deteccion
    detalle=[]
    por_ola={str(o.date()):{"primera_alerta":None,"anticipacion_dias":None,"activaciones":0} for o in olas}
    for d in disparos:
        candidatas=[o for o in olas if 0<=(o-d).days<=ventana]
        o=min(candidatas) if candidatas else None
        fin=d+pd.Timedelta(days=ventana)
        futuro=m.loc[d:fin]
        alza=float(futuro.max()/m.loc[d]-1) if m.loc[d]>0 else np.nan
        if o is not None:
            estado="asociada"
            item=por_ola[str(o.date())]
            if item["primera_alerta"] is None:
                item.update(primera_alerta=str(d.date()),anticipacion_dias=(o-d).days)
            item["activaciones"]+=1
        elif fin>m.index.max() or futuro.count()<max(1,int(.8*(ventana+1))):
            estado="censurada"
        elif alza>=alza_falsa:
            estado="alza_menor"
        else:
            estado="falsa"
        detalle.append({"fecha":str(d.date()),"ma7":round(float(m.loc[d]),1),
                       "alza_pct":round(100*alza,1),"ola":str(o.date()) if o else None,"estado":estado})
    def fechas(estado): return [d["fecha"] for d in detalle if d["estado"]==estado]
    return {"territorio":territorio,"ventana":ventana,"activaciones":len(disparos),
            "olas":por_ola,"falsas_alarmas":fechas("falsa"),
            "alzas_menores_sin_ola_mayor":fechas("alza_menor"),
            "censuradas":fechas("censurada"),"detalle":detalle}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comando", choices=["pronosticar", "alerta", "backtest"])
    parser.add_argument("territorio")
    parser.add_argument("--fecha-corte", default=None)
    parser.add_argument("--horizonte", type=int, default=14)
    parser.add_argument("--cortes", default="2020-09-15,2021-03-15,2021-12-01")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.comando == "pronosticar":
        if not args.fecha_corte:
            parser.error("pronosticar requiere --fecha-corte YYYY-MM-DD")
        try:
            print(pronosticar(args.territorio, args.fecha_corte, args.horizonte).to_string(index=False))
        except SerieNoDisponible as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
    elif args.comando == "alerta":
        if not args.fecha_corte:
            parser.error("alerta requiere --fecha-corte YYYY-MM-DD")
        try:
            for k, v in alerta(args.territorio, args.fecha_corte).items():
                print(f"{k}: {v}")
        except SerieNoDisponible as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
    elif args.comando == "backtest":
        cortes = [c.strip() for c in args.cortes.split(",") if c.strip()]
        print(backtest(args.territorio, cortes, args.horizonte).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
