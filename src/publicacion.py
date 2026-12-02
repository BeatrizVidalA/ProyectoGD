"""Frontera de publicación del tablero (no modifica el DW analítico).

Regla del proyecto: 1–4 en poblaciones <5.000 o desconocidas no se publican.
Para evitar reconstrucción por diferencias temporales, se reserva toda la serie
numérica de esos territorios (incluidos modelos, tasas y tooltips). Chile publica
el total nacional y regiones; si Unknown tiene conteos sensibles, se reserva
también Aysén como complemento fijo. Esto limita reconstrucción dentro del
tablero, no garantiza anonimato frente a fuentes públicas externas.
"""
import numpy as np
import pandas as pd

UMBRAL_POBLACION = 5000
COMPLEMENTO_CHILE = "Aysen, Chile"

def poblacion_protegida(p):
    return pd.isna(p) or not np.isfinite(float(p)) or float(p)<UMBRAL_POBLACION

def motivo_reserva(poblacion, complemento=False):
    if complemento:
        return "Reserva complementaria"
    if poblacion_protegida(poblacion):
        return "Población pequeña o desconocida"
    return ""

def conteo_publico(v, reservado=False):
    if reservado:
        return "Reservado"
    if pd.isna(v) or not np.isfinite(float(v)):
        return "Sin dato"
    return f"{v:,.0f}"

def etiqueta_protegida(v, reserva):
    """Etiqueta primaria <5 sin publicar magnitudes; complemento siempre reservado."""
    if reserva == "Población pequeña o desconocida" and pd.notna(v) and 1 <= v <= 4:
        return "<5"
    return conteo_publico(v,bool(reserva))

def publicar_corte(df, complementos=()):
    """Devuelve sólo columnas publicables; ni datos originales ni customdata ocultos."""
    out=df.copy()
    out["reserva"]=[motivo_reserva(p,k in complementos) for p,k in zip(out.poblacion,out.territorio)]
    reservado=out.reserva.ne("")
    out["casos_publicos"]=[etiqueta_protegida(v,r) for v,r in zip(out.confirmed,out.reserva)]
    out["muertes_publicas"]=[etiqueta_protegida(v,r) for v,r in zip(out.deaths,out.reserva)]
    for c in ["confirmed","deaths"]:
        out[c]=pd.to_numeric(out[c],errors="coerce").mask(reservado)
    pob=out.poblacion.where(out.poblacion.gt(0))
    out["casos_100k"]=1e5*out.confirmed.where(out.confirmed.ge(0))/pob
    out["muertes_100k"]=1e5*out.deaths.where(out.deaths.ge(0))/pob
    return out[["territorio","fecha","lat","long","poblacion","confirmed","deaths","casos_100k","muertes_100k","reserva","casos_publicos","muertes_publicas"]]
