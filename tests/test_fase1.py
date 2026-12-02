"""Pruebas pequeñas, independientes de la descarga histórica."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ingesta import cargar_reporte, cargar_reportes, main as ingesta_main
from descargar_reportes import _descargar_archivo, _validar_csv, BASE_URL
from territorios import main as territorios_main
from calidad import mediciones, reglas, indice_pais, cotejar_series
from construir_dw import crear_esquema, crear_vistas
from validar_dw import validar_dw


class IngestaTest(unittest.TestCase):
    def test_linaje_y_conversion(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "01-22-2020.csv"
            p.write_text("Province/State,Country/Region,Last Update,Confirmed,Deaths,Recovered\n,Chile,2020-01-22,abc,0,0\n", encoding="utf-8")
            df = cargar_reportes([p])
            self.assertEqual(df.loc[0, "archivo_origen"], p.name)
            self.assertEqual(df.loc[0, "fila_origen"], 1)
            self.assertEqual(df.loc[0, "sha256_origen"], hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(df.loc[0, "clave_raw"], "Chile")
            self.assertTrue(pd.isna(df.loc[0, "confirmed"]))
            self.assertEqual(df.loc[0, "errores_conversion"], 1)
            self.assertIn('abc', df.loc[0, "detalle_conversion"])

    def test_esquema_desconocido(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "01-22-2020.csv"
            p.write_text("x,y\n1,2\n")
            with self.assertRaises(ValueError):
                cargar_reporte(p)

    def test_calendario_incompleto(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "01-22-2020.csv"
            p.write_text("Province/State,Country/Region,Last Update,Confirmed,Deaths,Recovered\n,Chile,2020-01-22,1,0,0\n")
            destino = Path(d) / "salida.parquet"
            with patch.object(sys, "argv", ["ingesta", "--directorio", d,
                              "--desde", "2020-01-22", "--hasta", "2020-01-23",
                              "--destino", str(destino)]):
                self.assertEqual(ingesta_main(), 1)
            self.assertFalse(destino.exists())

    def test_csv_corrupto(self):
        with self.assertRaises(ValueError):
            _validar_csv(b"x,y\n1,2\n3\n")
        with self.assertRaises(ValueError):
            _validar_csv(b"x,y\n1,2\n", BASE_URL+"/01-22-2020.csv")

    def test_cache_manipulada(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.csv"
            p.write_text("x,y\n1,2\n")
            self.assertIsNone(_descargar_archivo("https://example.invalid/a.csv", p))
            self.assertTrue(p.with_suffix(".csv.sha256.json").exists())
            p.write_text("x,y\n9,9\n")
            from urllib.error import URLError
            with patch("descargar_reportes.urlopen", side_effect=URLError("sin red")):
                self.assertIsNotNone(_descargar_archivo("https://example.invalid/a.csv", p, 1))


class TerritoriosTest(unittest.TestCase):
    def test_uid_dependencias_y_condados(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p, uid, out = (root/n for n in ("reportes.parquet","uid.csv","territorios.parquet"))
            base = [
                ("Korea, South", None, "Korea, South", None),
                ("Aruba, Netherlands", "Aruba", "Netherlands", None),
                ("California, US", "California", "US", None),
                ("A, California, US", "California", "US", "A"),
                ("Los Angeles, CA, US", "Los Angeles, CA", "US", None),
                ("Puerto Rico, US", "Puerto Rico", "US", None),
                ("Adjuntas, Puerto Rico, US", "Puerto Rico", "US", "Adjuntas"),
            ]
            pd.DataFrame([dict(combined_key=k, province_state=pv, country_region=pa, admin2=a,
                               report_date=pd.Timestamp("2020-03-22"), etapa_esquema="etapa_3")
                          for k,pv,pa,a in base]).to_parquet(p,index=False)
            filas = [
                (1,"KOR","KR",None,"Korea, South",None,"Korea, South",5000),
                (2,"NLD","NL",None,"Netherlands",None,"Netherlands",3000),
                (3,"ABW","AW","Aruba","Netherlands",None,"Aruba, Netherlands",300),
                (4,"USA","US",None,"US",None,"US",10000),
                (5,"USA","US","California","US",None,"California, US",1000),
                (6,"USA","US","California","US","A","A, California, US",600),
                (7,"PRI","PR","Puerto Rico","US",None,"Puerto Rico, US",100),
                (8,"PRI","PR","Puerto Rico","US","Adjuntas","Adjuntas, Puerto Rico, US",10),
            ]
            pd.DataFrame([dict(UID=u,iso3=i,iso2=i2,Province_State=pv,Country_Region=pa,Admin2=a,
                               Combined_Key=k,Population=n,FIPS=None,Lat=1.,Long_=2.)
                          for u,i,i2,pv,pa,a,k,n in filas]).to_csv(uid,index=False)
            with patch.object(sys,"argv",["territorios","--parquet",str(p),"--uid",str(uid),"--destino",str(out)]):
                self.assertEqual(territorios_main(),0)
            t=pd.read_parquet(out).set_index("clave_raw")
            self.assertEqual(t.loc["Korea, South","nivel"],"pais")
            self.assertEqual(t.loc["Aruba, Netherlands","pais_iso3"],"ABW")
            self.assertEqual(t.loc["Aruba, Netherlands","nivel"],"pais")
            self.assertEqual(t.loc["A, California, US","estado_key"],"californiaus")
            self.assertEqual(t.loc["Los Angeles, CA, US","estado_key"],"californiaus")
            self.assertEqual(t.loc["A, California, US","population_ref"],10000)
            self.assertEqual(t.loc["Puerto Rico, US","nivel"],"pais")
            self.assertEqual(t.loc["Adjuntas, Puerto Rico, US","nivel"],"condado")
            self.assertEqual(t.loc["Adjuntas, Puerto Rico, US","pais_iso3"],"PRI")


class DWTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.parquet = raiz / "reportes.parquet"
        territorios = raiz / "territorios.parquet"
        claves = [
            ("US", "pais", None, 10000),
            ("State, US", "region_estado", "stateus", 1000),
            ("A, State, US", "condado", "stateus", 600),
            ("B, State, US", "condado", "stateus", 400),
            ("Other, US", "region_estado", "otherus", 1000),
            ("A alias, State, US", "condado", "stateus", 600),
        ]
        pd.DataFrame([dict(clave_raw=k, clave_uid_resuelta=("A, State, US" if "alias" in k else k),
                           match_uid=True, nivel=n, iso3="USA", iso2="US", pais_iso3="USA",
                           uid=(3 if "alias" in k else i+1), population=p, lat=1., long=2.,
                           estado_key=e, population_ref=10000.)
                      for i,(k,n,e,p) in enumerate(claves)]).to_parquet(territorios,index=False)
        filas = []
        def agregar(d,k,c,m=0):
            filas.append(dict(report_date=pd.Timestamp(f"2020-01-{d:02d}"), clave_raw=k,
                              archivo_origen=f"01-{d:02d}-2020.csv", fila_origen=len(filas)+1,
                              sha256_origen="a"*64, confirmed=c, deaths=m, recovered=0, active=(c-m if m is not None else None),
                              incident_rate=0., case_fatality_ratio=0., etapa_esquema="etapa_1",
                              errores_conversion=0, detalle_conversion=None))
        # Jan 1: state subtotal overlaps its two counties; Other is disjoint.
        agregar(1,"State, US",100,10)
        agregar(1,"A, State, US",60,6)
        agregar(1,"B, State, US",40,4)
        agregar(1,"Other, US",50,5)
        # Jan 2: national total takes priority even when deaths are missing.
        agregar(2,"US",180,None)
        filas[-1]["active"] = None
        agregar(2,"State, US",110,11)
        agregar(2,"A, State, US",65,7)
        agregar(2,"A alias, State, US",66,7)
        agregar(2,"B, State, US",55,5)
        # Jan 3: two counties only; the quarantined previous observation yields NULL.
        agregar(3,"A, State, US",63,7)
        agregar(3,"B, State, US",50,5)
        # Jan 4: State follows a two-day gap.
        agregar(4,"State, US",140,12)
        agregar(4,"State, US",140,12)  # coherent duplicate
        pd.DataFrame(filas).to_parquet(self.parquet,index=False)
        self.con=duckdb.connect()
        self.addCleanup(self.con.close)
        crear_esquema(self.con,self.parquet,territorios)
        crear_vistas(self.con)
        for t in ("vacunacion","restricciones"):
            self.con.execute(f"CREATE TABLE {t}(iso3 VARCHAR, fecha DATE)")

    def test_rollup(self):
        r=self.con.execute("SELECT confirmed,deaths,poblacion FROM v_nacional_acum ORDER BY fecha").fetchall()
        self.assertEqual(r,[(150,15,10000),(180,None,10000),(113,12,10000),(140,12,10000)])

    def test_conflicto_y_linaje(self):
        r=self.con.execute("SELECT n_fuentes,conflicto,confirmed FROM fact_covid WHERE conflicto").fetchall()
        self.assertEqual(r,[(2,True,None)])
        self.assertEqual(self.con.execute("SELECT count(*) FROM v_linaje WHERE conflicto").fetchone()[0],2)

    def test_brecha_y_retroceso(self):
        r=self.con.execute("""SELECT dias_desde_anterior,delta_confirmed,new_confirmed
             FROM fact_covid JOIN dim_territorio USING(territorio_id)
             WHERE territorio_key='State, US' AND fecha=DATE '2020-01-04'""").fetchone()
        self.assertEqual(r,(2,30,None))
        r=self.con.execute("""SELECT new_confirmed,retroceso_confirmed
             FROM fact_covid JOIN dim_territorio USING(territorio_id)
             WHERE territorio_key='A, State, US' AND fecha=DATE '2020-01-03'""").fetchone()
        self.assertEqual(r,(None,None))
        r=self.con.execute("""SELECT new_confirmed,retroceso_confirmed
             FROM fact_covid JOIN dim_territorio USING(territorio_id)
             WHERE territorio_key='B, State, US' AND fecha=DATE '2020-01-03'""").fetchone()
        self.assertEqual(r,(-5,True))
        self.assertEqual(self.con.execute("SELECT count(*) FROM grupos_observados WHERE n_fuentes=2 AND NOT conflicto").fetchone()[0],1)

    def test_calidad_calculada(self):
        m = mediciones(self.con)
        self.assertEqual(m["grupos_conflictivos"],1)
        self.assertEqual(m["conversiones_invalidas"],0)
        self.assertTrue(all(r["estado"] in ("ok","warn","fail") for r in reglas(m)))
        i = indice_pais(self.con)
        self.assertTrue(i["indice"].between(0,100).all())

    def test_join_externo_duplicado(self):
        self.con.execute("INSERT INTO vacunacion VALUES ('USA', DATE '2020-01-01'), ('USA', DATE '2020-01-01')")
        with self.assertRaises(ValueError):
            validar_dw(self.con,self.parquet)

    def test_validacion_y_rechazo(self):
        validar_dw(self.con,self.parquet)
        self.con.execute("INSERT INTO fact_covid SELECT * FROM fact_covid LIMIT 1")
        with self.assertRaises(ValueError):
            validar_dw(self.con,self.parquet)


if __name__=="__main__":
    unittest.main()
