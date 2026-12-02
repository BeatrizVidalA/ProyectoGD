"""P7: cobertura de vacunación OWID desde el DW y mortalidad JHU.
Semanas completas; última cobertura observada hasta el domingo (máximo 28 días).
Sin relleno desde el futuro ni cero inventado. Spearman descriptivo con número
de pares por rezago; no demuestra causalidad ni independencia temporal.
"""

from __future__ import annotations

import sys
import json
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, linregress

sys.path.insert(0, str(Path(__file__).parent))
from metricas import diario, cobertura_pasada

DW = Path("data/dw/covid.duckdb")
OWID = Path("data/raw/owid_vaccinations.csv")
PAISES = ["CHL", "PER", "USA", "BRA"]
NOMBRES = {"CHL": "Chile", "PER": "Perú", "USA": "EE.UU.", "BRA": "Brasil"}



def fallecidos_semana(pais):
    with duckdb.connect(str(DW),read_only=True) as con:
        df=con.execute("SELECT fecha,deaths,poblacion FROM v_nacional_dia WHERE pais_iso3=? ORDER BY fecha",[pais]).df()
    df["fecha"]=pd.to_datetime(df.fecha)
    df=df.set_index("fecha")
    n=diario(df,pais,"deaths")
    pob=df.poblacion.dropna()
    if pob.empty or pob.iloc[-1]<=0:
        return n.resample("W").sum()*np.nan
    # Complete weeks only: no extrapolation of partial weekly counts.
    return (1e5*n/pob.iloc[-1]).resample("W").sum(min_count=7)


def vacunacion_semana(pais):
    with duckdb.connect(str(DW),read_only=True) as con:
        v=con.execute("""SELECT fecha,people_fully_vaccinated_per_hundred AS cobertura
                       FROM vacunacion WHERE iso3=? AND NOT es_agregado ORDER BY fecha""",[pais]).df()
    v["fecha"]=pd.to_datetime(v.fecha)
    s=v.set_index("fecha").cobertura
    indice=pd.date_range("2020-01-26","2023-03-12",freq="W")
    return cobertura_pasada(s,indice,max_dias=28)


def analizar_pais(pais):
    muertes=fallecidos_semana(pais)
    vac=vacunacion_semana(pais).reindex(muertes.index)
    out={"pais":pais}
    rhos=[]
    for lag in range(9):
        y=muertes.shift(-lag)
        mask=vac.notna() & y.notna()
        rho=float(spearmanr(vac[mask],y[mask]).statistic) if mask.sum()>=3 and vac[mask].nunique()>1 and y[mask].nunique()>1 else None
        rhos.append((lag,round(rho,3) if rho is not None else None,int(mask.sum())))
    out["spearman_por_lag"]=rhos
    bajo=muertes[vac.lt(50)].dropna()
    alto=muertes[vac.ge(50)].dropna()
    out.update(fallecidos_100k_sem_antes_50pct=round(float(bajo.mean()),2) if len(bajo) else None,
               fallecidos_100k_sem_despues_50pct=round(float(alto.mean()),2) if len(alto) else None,
               semanas_antes_50pct=len(bajo),semanas_despues_50pct=len(alto),
               semanas_sin_cobertura=int(vac.isna().sum()))
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    Path("reports").mkdir(exist_ok=True)
    resultados = []
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    for ax, pais in zip(axes.ravel(), PAISES):
        r = analizar_pais(pais)
        resultados.append(r)
        muertes = fallecidos_semana(pais)
        vac = vacunacion_semana(pais).reindex(muertes.index)
        y = muertes.shift(-4)  # lag de 4 semanas
        mask = vac.notna() & y.notna()
        ax.scatter(vac[mask], y[mask], s=18, alpha=0.6, color="#4a6fa5", edgecolor="#233", linewidth=0.4)
        if mask.sum() > 10 and vac[mask].nunique()>1:
            z = np.polyfit(vac[mask], y[mask], 1)
            xs = np.linspace(0, 100, 100)
            ax.plot(xs, np.polyval(z, xs), color="#b3543f", linestyle="--", linewidth=2)
        ax.set_xlabel("Población con vacunación completa, % (OWID)")
        ax.set_ylabel("Fallecidos por 100.000 hab., 4 semanas después")
        ax.set_title(NOMBRES[pais])
        ax.grid(alpha=0.25)
    fig.suptitle("Cobertura de vacunación vs mortalidad reportada 4 semanas después", fontsize=11)
    plt.tight_layout()
    plt.savefig("reports/fig_p7_vacunacion.png", dpi=150)
    plt.close()

    for r in resultados:
        print("=" * 60, NOMBRES[r["pais"]])
        print(f"Fall./100k/sem antes de 50 % vacunados:  {r['fallecidos_100k_sem_antes_50pct']}")
        print(f"Fall./100k/sem después de 50 % vacunados: {r['fallecidos_100k_sem_despues_50pct']}")
        print(f"Semanas antes/después del 50 %: {r['semanas_antes_50pct']} / {r['semanas_despues_50pct']}")
        print("Spearman cobertura(t) ~ fallecidos(t+lag):")
        for lag,rho,n in r["spearman_por_lag"]:
            print(f"lag {lag}: rho={rho}; pares={n}")
    Path("reports/p7_vacunacion.json").write_text(json.dumps(resultados,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Asociación ecológica descriptiva; no causal. Sin p-valores ingenuos por dependencia temporal.")
    print("\nEscrito reports/fig_p7_vacunacion.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
