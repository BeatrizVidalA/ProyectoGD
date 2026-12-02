"""Contrato común: reportado firmado, analítico depurado, publicación aparte."""
import numpy as np
import pandas as pd

# Eventos identificados en la auditoría histórica; no son diagnóstico clínico.
EVENTOS = {
    ("*", "confirmed"): ["2022-05-23"],
    ("CHL", "confirmed"): ["2020-06-17"],
    ("CHL", "deaths"): ["2020-07-17", "2022-03-21"],
    ("COL", "confirmed"): ["2020-11-02"],
    ("PER", "deaths"): ["2021-06-02"],
}

def calendario(s):
    s = s.sort_index()
    if s.empty:
        return s
    if s.index.has_duplicates:
        raise ValueError("Fecha duplicada en serie")
    return s.asfreq("D")

def diario(df, territorio, variable="confirmed"):
    """No redistribuye brechas ni retrocesos; cero observado es válido."""
    s = calendario(df[variable].astype(float))
    s = s.where(s.ge(0))
    n = s.diff().where(s.diff().ge(0))
    clave = territorio.upper()
    # Las correcciones nacionales no se trasladan automáticamente a una región.
    fechas = EVENTOS.get(("*", variable), []) + EVENTOS.get((clave, variable), [])
    return n.mask(n.index.isin(pd.to_datetime(fechas)))

def ma7(s, min_dias=4):
    return calendario(s).rolling(7, min_periods=min_dias).mean()

def tasa(s, poblacion):
    return 1e5 * s / poblacion if pd.notna(poblacion) and poblacion > 0 else s * np.nan

def cierre(df):
    """Última fila al corte, incluidos nulos; sin máximo histórico ni relleno."""
    return df.sort_index().iloc[-1]

def cfr_pareada(casos, muertes, frecuencia=None):
    pares = pd.concat([casos.rename("casos"), muertes.rename("muertes")],axis=1).dropna()
    if frecuencia:
        tot = pares.resample(frecuencia).sum(min_count=1)
        tot["dias_validos"] = pares.resample(frecuencia).size()
        tot["cfr"] = 100 * tot.muertes / tot.casos.where(tot.casos>0)
        return tot
    return 100 * pares.muertes.sum() / pares.casos.sum() if pares.casos.sum()>0 else np.nan

def cobertura_pasada(s, indice, max_dias=28):
    """Última observación disponible, jamás hacia atrás; caducidad explícita."""
    s = s.dropna().sort_index()
    return s.reindex(indice, method="ffill", tolerance=pd.Timedelta(days=max_dias))
