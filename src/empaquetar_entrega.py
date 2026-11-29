"""Crea paquete verificable sin datos raw, entorno virtual ni documentos obsoletos."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile
import nbformat
from nbclient import NotebookClient
from pypdf import PdfReader

ROOT=Path.cwd()
OUT=ROOT/"dist"
REPORTS=ROOT/"reports"
NOTEBOOKS=ROOT/"notebooks"

def huella(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def ejecutar_notebooks():
    nombres=["Hito 1.ipynb","Hito 2.ipynb","Hito 3.ipynb"]
    ejecutados=[]
    for n in nombres:
        p=NOTEBOOKS/n
        nb=nbformat.read(p,as_version=4)
        nbformat.validate(nb)
        nb=NotebookClient(nb,timeout=600,kernel_name="python3",resources={"metadata":{"path":str(ROOT)}}).execute()
        assert all(c.execution_count is not None and not any(o.output_type=="error" for o in c.outputs)
                   for c in nb.cells if c.cell_type=="code")
        nbformat.write(nb,p)
        ejecutados.append(nb)
        print("Notebook ejecutado:",n)
    # Compilación de las salidas comprobadas, no se afirma una cuarta ejecución.
    combined=nbformat.v4.new_notebook(metadata=ejecutados[0].metadata)
    for nb in ejecutados: combined.cells.extend(nb.cells)
    nbformat.write(combined,NOTEBOOKS/"proyecto completo.ipynb")
    shutil.copy2(NOTEBOOKS/"Hito 1.ipynb",NOTEBOOKS/"00_exploracion.ipynb")

def empaquetar():
    OUT.mkdir(exist_ok=True)
    stage=OUT/"Proyecto_Sala_de_Crisis_2026-2"
    if stage.exists(): shutil.rmtree(stage)
    stage.mkdir()
    def copia(p):
        dst=stage/p.relative_to(ROOT);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst)
    esenciales=["README.md","requirements.txt","contribuciones.md","ROADMAP.md",
        "docs/diccionario_datos.md","docs/informe_tecnico.pdf","docs/informe_comite.pdf",
        "docs/cierre_fase1.md","docs/cierre_fase2.md","docs/cierre_faseC.md","docs/guion_video.md",
        "data/clean/daily_reports.parquet","data/clean/territorios.parquet","data/dw/covid.duckdb",
        "reports/validacion_fase1.json","reports/validacion_fase2.json","reports/calidad_reglas.json",
        "reports/calidad_pais.csv","reports/benchmark.json","reports/demo_video.json","reports/demo_video_biobio.json",
        "reports/hallazgos_p1_p6.md","reports/hallazgos_restricciones.md","reports/olap_consultas.txt",
        "reports/perfil_enero_junio_2020.html","reports/entorno_ci.txt"]
    for n in esenciales: copia(ROOT/n)
    for folder,pattern in [("src","*.py"),("tests","*.py"),("dashboard","app.py"),("notebooks","Hito *.ipynb"),
                           ("reports","p[1-7]_*.csv"),("reports","p[1-7]_*.json"),("reports","fig_*.png"),
                           ("reports/ci-fase1/capturas","*.png")]:
        for p in (ROOT/folder).glob(pattern):
            if p.is_file(): copia(p)
    for n in ("proyecto completo.ipynb","00_exploracion.ipynb"): copia(NOTEBOOKS/n)
    for n,limit in [("informe_tecnico.pdf",15),("informe_comite.pdf",2)]:
        assert 1<=len(PdfReader(stage/"docs"/n).pages)<=limit
    inventario=[{"ruta":str(p.relative_to(stage)).replace("\\","/"),"bytes":p.stat().st_size,"sha256":huella(p)} for p in sorted(stage.rglob("*")) if p.is_file()]
    (stage/"MANIFIESTO.json").write_text(json.dumps(inventario,indent=2,ensure_ascii=False),encoding="utf-8")
    zip_path=OUT/(stage.name+".zip")
    with zipfile.ZipFile(zip_path,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file(): z.write(p,arcname=str(p.relative_to(stage)))
    with zipfile.ZipFile(zip_path) as z:
        assert z.testzip() is None
        assert set(esenciales).issubset(z.namelist())
        assert not any(n.startswith("data/raw/") or n.startswith(".git/") for n in z.namelist())
    out={"zip":zip_path.name,"bytes":zip_path.stat().st_size,"sha256":huella(zip_path),"archivos":len(inventario)+1,
         "pdf_tecnico_paginas":len(PdfReader(stage/"docs/informe_tecnico.pdf").pages),
         "pdf_comite_paginas":len(PdfReader(stage/"docs/informe_comite.pdf").pages),
         "notebooks_ejecutados":3,"video":"pendiente equipo","contribuciones":"confirmar nombres y aportes reales"}
    (OUT/"verificacion_entrega.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(out,ensure_ascii=False,indent=2))
    return zip_path

if __name__=="__main__":
    ejecutar_notebooks()
    empaquetar()
