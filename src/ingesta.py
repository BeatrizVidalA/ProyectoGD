"""Ingesta de los reportes diarios de Johns Hopkins CSSE.

Unifica los cinco esquemas publicados entre 2020-01-22 y 2023-03-09:

- `etapa_1` (2020-01-22 a 2020-02-29): `Province/State, Country/Region, Last Update, Confirmed, Deaths, Recovered`.
- `etapa_2` (2020-03-01 a 2020-03-21): añade `Latitude, Longitude`.
- `etapa_3` (2020-03-22 a 2020-05-28): `FIPS, Admin2, Province_State, Country_Region, Last_Update, Lat, Long_, ..., Active, Combined_Key`.
- `etapa_4` (2020-05-29 a 2020-11-08): añade `Incidence_Rate, Case-Fatality_Ratio`.
- `etapa_5` (2020-11-09 a 2023-03-09): renombra las dos últimas a `Incident_Rate, Case_Fatality_Ratio`.

Reglas de la capa limpia:

- Los nombres quedan en `snake_case`; `report_date` viene del nombre del
  archivo (`MM-DD-YYYY.csv`) y `last_update` se conserva como el momento en
  que JHU actualizó la fila, nunca como fecha de observación.
- `etapa_esquema` indica el esquema detectado por el conjunto de columnas
  crudas (antes de renombrar). Si un archivo no encaja en ninguna etapa
  conocida, se rechaza; nunca se fuerza el encaje.
- `clave_raw` replica la convención `province_state, country_region` de JHU
  (o `country_region` si no hay provincia): es la llave de linaje (con
  `report_date` identifica el archivo; el ordinal y hash identifican el registro) y del cruce con
  la tabla de identidad territorial.
- Las columnas que aún no existían en una etapa quedan nulas en la
  consolidación; no se inventan valores ni se imputan.
- `FIPS` se guarda como texto de 5 dígitos (con ceros a la izquierda);
  `confirmed`, `deaths`, `recovered` y `active` quedan como enteros nulos.

Uso:

    python src/ingesta.py                 # consolida todo y escribe Parquet + validación + medición
    python src/ingesta.py --desde 2020-03-01 --hasta 2020-04-30
    python src/ingesta.py --sin-escribir   # solo valida, no escribe Parquet
    python src/ingesta.py --sin-medicion   # omite el benchmark CSV vs Parquet
"""

from __future__ import annotations

import argparse
import hashlib
import json
from io import BytesIO
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd

from territorios import construir_clave_cruda

RAW_DIR = Path("data/raw/daily_reports")
PARQUET_DESTINO = Path("data/clean/daily_reports.parquet")

RENOMBRAR = {
    "Province/State": "province_state", "Province_State": "province_state",
    "Country/Region": "country_region", "Country_Region": "country_region",
    "Last Update": "last_update", "Last_Update": "last_update",
    "Latitude": "lat", "Lat": "lat", "Longitude": "long", "Long_": "long",
    "Incidence_Rate": "incident_rate", "Incident_Rate": "incident_rate",
    "Case-Fatality_Ratio": "case_fatality_ratio",
    "Case_Fatality_Ratio": "case_fatality_ratio",
}

# Firmas crudas (tras snake_case y sin intercapas de renombrado) por etapa.
ETAPAS: dict[str, frozenset[str]] = {
    "etapa_1": frozenset(
        "province_state,country_region,last_update,confirmed,deaths,recovered".split(",")),
    "etapa_2": frozenset(
        "province_state,country_region,last_update,confirmed,deaths,recovered,latitude,longitude".split(",")),
    "etapa_3": frozenset(
        "fips,admin2,province_state,country_region,last_update,lat,long,"
        "confirmed,deaths,recovered,active,combined_key".split(",")),
    "etapa_4": frozenset(
        "fips,admin2,province_state,country_region,last_update,lat,long,"
        "confirmed,deaths,recovered,active,combined_key,incidence_rate,case_fatality_ratio".split(",")),
    "etapa_5": frozenset(
        "fips,admin2,province_state,country_region,last_update,lat,long,"
        "confirmed,deaths,recovered,active,combined_key,incident_rate,case_fatality_ratio".split(",")),
}
FIRMA_A_ETAPA = {firma: etapa for etapa, firma in ETAPAS.items()}

COLUMNAS_ENTERAS = ("confirmed", "deaths", "recovered", "active")
COLUMNAS_TEXTO = ("admin2", "province_state", "country_region", "combined_key")
COLUMNAS_NUMERICAS = ("lat", "long", "incident_rate", "case_fatality_ratio")


def normalizar_columnas(columnas) -> list[str]:
    """snake_case: minúsculas, sin tildes de formato, sin caracteres ajenos a [a-z0-9]."""
    indice = pd.Index(list(columnas))
    return list(
        indice.str.strip().str.lower()
        .str.replace(r"[^a-z0-9]+", "_", regex=True)
        .str.strip("_")
    )


def etapa_de(columnas_crudas) -> str:
    """Detecta la etapa por el conjunto de columnas crudas normalizadas."""
    return FIRMA_A_ETAPA.get(frozenset(normalizar_columnas(columnas_crudas)),
                             "etapa_desconocida")


def nombre_a_fecha(nombre: str) -> date:
    """Convierte `MM-DD-YYYY.csv` a fecha; falla explícitamente si no encaja."""
    try:
        return pd.to_datetime(Path(nombre).stem, format="%m-%d-%Y", errors="raise").date()
    except ValueError as error:
        raise ValueError(f"Nombre de archivo no reconocido: {nombre}") from error


def cargar_reporte(ruta: Path) -> pd.DataFrame:
    """Carga un reporte diario ya estandarizado a la capa limpia."""
    contenido = ruta.read_bytes()
    huella = hashlib.sha256(contenido).hexdigest()
    manifiesto = ruta.with_suffix(ruta.suffix + ".sha256.json")
    if manifiesto.exists():
        previo = json.loads(manifiesto.read_text(encoding="utf-8"))
        if previo.get("sha256") != huella:
            raise ValueError(f"Hash de origen distinto del manifiesto: {ruta}")
    crudo = pd.read_csv(BytesIO(contenido))
    etapa = etapa_de(crudo.columns)
    if crudo.empty or etapa == "etapa_desconocida":
        raise ValueError(f"Reporte vacío o esquema desconocido: {ruta}")

    df = crudo.rename(columns=RENOMBRAR)
    df.columns = normalizar_columnas(df.columns)
    df["archivo_origen"] = ruta.name
    df["fila_origen"] = range(1, len(df) + 1)
    df["sha256_origen"] = huella
    errores = pd.Series(0, index=df.index, dtype="int16")
    detalle = {}

    def registrar(columna, original, convertido):
        invalidos = original.notna() & convertido.isna()
        errores.loc[invalidos] += 1
        for i, valor in original[invalidos].items():
            detalle.setdefault(i, {})[columna] = str(valor)

    def numerico_finito(serie):
        n = pd.to_numeric(serie, errors="coerce")
        return n.mask(n.isin([float("inf"), -float("inf")]))

    if "last_update" in df:
        original = df["last_update"]
        convertido = pd.to_datetime(original, format="mixed", errors="coerce", utc=True)
        registrar("last_update", original, convertido)
        df["last_update"] = convertido

    if "fips" in df:
        original = df["fips"]
        fips = numerico_finito(original)
        fips = fips.where(fips.mod(1).eq(0))
        registrar("fips", original, fips)
        fips = fips.astype("Int64")
        df["fips"] = fips.astype("string").str.zfill(5)

    for columna in COLUMNAS_TEXTO:
        if columna in df:
            df[columna] = df[columna].astype("string")

    for columna in COLUMNAS_ENTERAS:
        if columna in df:
            numerico = numerico_finito(df[columna])
            numerico = numerico.where(numerico.mod(1).eq(0))
            registrar(columna, df[columna], numerico)
            df[columna] = numerico.astype("Int64")

    for columna in COLUMNAS_NUMERICAS:
        if columna in df:
            convertido = numerico_finito(df[columna])
            registrar(columna, df[columna], convertido)
            df[columna] = convertido

    df["errores_conversion"] = errores
    df["detalle_conversion"] = pd.Series(
        {i: json.dumps(v, ensure_ascii=False) for i, v in detalle.items()},
        dtype="string").reindex(df.index)
    df["report_date"] = pd.Timestamp(nombre_a_fecha(ruta.name))
    df["etapa_esquema"] = etapa
    return df


def listar_reportes(directorio: Path, desde: date | None, hasta: date | None) -> list[Path]:
    archivos = []
    for ruta in sorted(directorio.glob("*.csv")):
        try:
            fecha = nombre_a_fecha(ruta.name)
        except ValueError:
            continue  # se reporta aparte en validar()
        if desde and fecha < desde:
            continue
        if hasta and fecha > hasta:
            continue
        archivos.append(ruta)
    return archivos


def cargar_reportes(archivos: list[Path]) -> pd.DataFrame:
    frames = [cargar_reporte(ruta) for ruta in archivos]
    if not frames:
        raise ValueError("No hay reportes en el rango indicado.")
    df = pd.concat(frames, ignore_index=True, sort=False)
    for col in (*COLUMNAS_TEXTO, *COLUMNAS_ENTERAS, *COLUMNAS_NUMERICAS, "fips"):
        if col not in df:
            df[col] = pd.NA
    df["clave_raw"] = construir_clave_cruda(df)
    if (df["clave_raw"].isna() | df["clave_raw"].eq("").fillna(False)).any():
        raise ValueError("Observaciones sin clave territorial")
    return df


def validar(df: pd.DataFrame, archivos: list[Path]) -> None:
    print("== Validación de la consolidación ==")
    print(f"Archivos procesados: {len(archivos)}")
    print(f"Filas consolidadas: {len(df):,}; columnas: {len(df.columns)}")
    print(f"report_date: {df['report_date'].min().date()} a {df['report_date'].max().date()}"
          f" ({df['report_date'].nunique()} fechas)")
    print("\nFilas por etapa de esquema:")
    print(df.groupby("etapa_esquema").size().rename("filas").to_string())
    desconocidas = df.loc[df["etapa_esquema"].eq("etapa_desconocida"), "report_date"].unique()
    if len(desconocidas):
        print(f"ATENCIÓN: {len(desconocidas)} fecha(s) con esquema desconocido: "
              + ", ".join(str(pd.Timestamp(d).date()) for d in sorted(desconocidas)))
    else:
        print("Ningún archivo quedó con etapa_desconocida.")

    print("\nNulos en columnas clave (% del total):")
    clave = ["confirmed", "deaths", "recovered", "active", "incident_rate",
             "case_fatality_ratio", "fips", "lat", "long"]
    for columna in clave:
        if columna in df:
            nulos = int(df[columna].isna().sum())
            print(f"  {columna:20s} {nulos:>9,}  ({100 * nulos / len(df):5.1f} %)")

    por_fecha = df.groupby("report_date").size()
    print(f"\nFilas por reporte: mín {por_fecha.min():,}; "
          f"mediana {int(por_fecha.median()):,}; máx {por_fecha.max():,}")


def medir(df: pd.DataFrame, archivos: list[Path], parquet: Path, repeticiones: int = 2) -> None:
    bytes_csv = sum(a.stat().st_size for a in archivos)
    bytes_parquet = parquet.stat().st_size
    print("\n== Tamaño en disco ==")
    print(f"CSV (suma de {len(archivos)} archivos): {bytes_csv / 1e6:,.1f} MB")
    print(f"Parquet:                               {bytes_parquet / 1e6:,.1f} MB"
          f"  ({100 * bytes_parquet / bytes_csv:.1f} % del CSV)")

    print("\n== Tiempo de lectura (mejor de "
          f"{repeticiones} repeticiones) ==")
    mejor_csv = min(_tiempo(lambda: cargar_reportes(archivos)) for _ in range(repeticiones))
    mejor_parquet = min(_tiempo(lambda: pd.read_parquet(parquet)) for _ in range(repeticiones))
    print(f"Leer y consolidar CSV: {mejor_csv:6.2f} s")
    print(f"Leer Parquet:          {mejor_parquet:6.2f} s"
          f"  ({mejor_csv / mejor_parquet:.1f}x más rápido)")


def _tiempo(funcion) -> float:
    inicio = time.perf_counter()
    funcion()
    return time.perf_counter() - inicio


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desde", type=date.fromisoformat, default=None,
                        help="Fecha inicial ISO (incluida) según el nombre del archivo.")
    parser.add_argument("--hasta", type=date.fromisoformat, default=None,
                        help="Fecha final ISO (incluida) según el nombre del archivo.")
    parser.add_argument("--directorio", type=Path, default=RAW_DIR,
                        help="Carpeta con los CSV crudos.")
    parser.add_argument("--destino", type=Path, default=PARQUET_DESTINO,
                        help="Ruta del Parquet de salida.")
    parser.add_argument("--sin-escribir", action="store_true",
                        help="Solo valida; no escribe el Parquet.")
    parser.add_argument("--sin-medicion", action="store_true",
                        help="Omite el benchmark CSV vs Parquet.")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    if not args.directorio.exists():
        print(f"No existe la carpeta de crudos: {args.directorio}", file=sys.stderr)
        return 1

    archivos = listar_reportes(args.directorio, args.desde, args.hasta)
    inesperados = sorted(set(args.directorio.glob("*.csv")) - set(archivos))
    if inesperados and (args.desde or args.hasta) is None:
        print("ATENCIÓN: archivos con nombre no reconocido:", file=sys.stderr)
        for ruta in inesperados:
            print(f"  - {ruta.name}", file=sys.stderr)
    if not archivos:
        print("No hay reportes en el rango indicado.", file=sys.stderr)
        return 1

    inicio = args.desde or date(2020, 1, 22)
    fin = args.hasta or date(2023, 3, 9)
    esperadas = set(pd.date_range(inicio, fin).date)
    presentes = [nombre_a_fecha(a.name) for a in archivos]
    if set(presentes) != esperadas or len(presentes) != len(esperadas):
        print(f"Calendario inválido: faltan {len(esperadas-set(presentes))}, sobran {len(set(presentes)-esperadas)} fechas", file=sys.stderr)
        return 1
    df = cargar_reportes(archivos)
    validar(df, archivos)
    print(f"Conversiones inválidas detectadas: {df.errores_conversion.sum()}")

    if inicio == date(2020, 1, 22) and fin == date(2023, 3, 9):
        if df["etapa_esquema"].nunique() != 5:
            raise ValueError("La carga histórica debe contener los cinco esquemas")
        print(f"Referencia anterior: 4.287.473 observaciones; diferencia: {len(df)-4287473:+,}")
    if args.sin_escribir:
        return 0

    args.destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = args.destino.with_suffix(".tmp.parquet")
    df.to_parquet(temporal, index=False)
    temporal.replace(args.destino)
    print(f"\nParquet escrito en {args.destino}")

    if not args.sin_medicion:
        medir(df, archivos, args.destino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
