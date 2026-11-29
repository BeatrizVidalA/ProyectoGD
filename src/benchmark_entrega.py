"""Benchmark local: lectura de todas las filas y columnas, una pasada por formato.
No equipara tiempo de parseo CSV con toda la normalización. Caché del SO no
controlada; no es prueba de rendimiento en producción.
"""
from pathlib import Path
from time import perf_counter
import json
import pandas as pd
import pyarrow.parquet as pq
from ingesta import RAW_DIR,listar_reportes,PARQUET_DESTINO

def main():
    archivos=listar_reportes(RAW_DIR,None,None)
    assert len(archivos)==1143
    t=perf_counter()
    n=sum(len(pd.read_csv(p)) for p in archivos)
    csv_s=perf_counter()-t
    t=perf_counter()
    npq=sum(b.num_rows for b in pq.ParquetFile(PARQUET_DESTINO).iter_batches(batch_size=65536))
    parquet_s=perf_counter()-t
    assert n==npq
    out=dict(filas=n,csv_bytes=sum(p.stat().st_size for p in archivos),
             parquet_bytes=PARQUET_DESTINO.stat().st_size,csv_seg=round(csv_s,3),
             parquet_seg=round(parquet_s,3),metodo="Lectura de todas las columnas: pandas CSV por archivo, PyArrow Parquet por lotes; una pasada, caché no controlada.")
    Path("reports/benchmark.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print(out)

if __name__=="__main__":
    main()
