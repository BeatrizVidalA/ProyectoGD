"""Prueba de integración, requiere DW reconstruido. No altera los datos."""
import json
import os
import sys
import unittest
from pathlib import Path
from datetime import date
import duckdb
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
DW=Path(os.environ.get("COVID_DW",str(ROOT/"data/dw/covid.duckdb")))
sys.path.insert(0,str(ROOT/"src"))

@unittest.skipUnless(DW.exists(),"Requiere DW histórico")
class DashboardRealTest(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest
        self.at=AppTest.from_file(str(ROOT/"dashboard/app.py"),default_timeout=90)
        self.at.run()
        self.assertFalse(self.at.exception,list(self.at.exception))

    def rerun(self):
        self.at.run()
        self.assertFalse(self.at.exception,list(self.at.exception))

    def charts(self):
        return [json.loads(x.proto.spec) for x in self.at.get("plotly_chart")]

    def test_chile_mundo_y_pronostico(self):
        self.assertEqual(self.at.selectbox(key="pais").value,"CHL")
        self.assertEqual(len(self.at.checkbox),0)
        self.assertTrue(any(m.label=="Casos acumulados" and m.value=="5,192,286" for m in self.at.metric))
        titles=[c["layout"]["title"]["text"] for c in self.charts()]
        self.assertIn("Mapa mundial",titles)
        self.assertIn("Mapa regional de Chile",titles)
        self.at.date_input(key="corte").set_value(date(2022,1,15))
        self.rerun()
        self.assertTrue(any("14/14" in m.value for m in self.at.markdown))
        titles=[c["layout"]["title"]["text"] for c in self.charts()]
        self.assertTrue(any("horizonte 14 días" in t for t in titles))
        self.assertTrue(any(m.label=="Alerta temprana" for m in self.at.metric))
        self.at.radio(key="nivel").set_value("Región de Chile")
        self.rerun()
        self.assertEqual(self.at.selectbox(key="region").value,"Biobio, Chile")
        self.at.date_input(key="corte").set_value(date(2020,2,1))
        self.rerun()
        self.assertTrue(any("Sin datos" in w.value for w in self.at.warning))
        self.assertTrue(any("Sin datos regionales" in i.value for i in self.at.info))

    def test_supresion_territorio_y_mapas(self):
        with duckdb.connect(str(DW),read_only=True) as con:
            p=con.execute("""SELECT pais_iso3 FROM v_nacional_acum
            WHERE fecha=DATE '2023-03-09' AND poblacion<5000 AND poblacion>0
            ORDER BY poblacion LIMIT 1""").fetchone()
        self.assertIsNotNone(p,"No se encontró territorio pequeño")
        self.at.selectbox(key="pais").select(p[0])
        self.rerun()
        self.assertTrue(any("Supresión obligatoria" in w.value for w in self.at.warning))
        self.assertFalse(any(m.label=="Casos acumulados" for m in self.at.metric))
        self.assertFalse(any(m.label=="Alerta temprana" for m in self.at.metric))
        tablas=[x.value for x in self.at.dataframe]
        mundo=next(t for t in tablas if "Territorio" in t and p[0] in t.Territorio.values)
        fila=mundo.loc[mundo.Territorio.eq(p[0])].iloc[0]
        for col in ["Casos","Fallecidos"]:
            self.assertIn(fila[col],("Reservado","<5"))
        for col in ["Casos/100k","Fallecidos/100k"]:
            self.assertEqual(fila[col],"Reservado")
        for spec in self.charts():
            for trace in spec.get("data",[]):
                for label in trace.get("text",[]) or []:
                    if isinstance(label,str) and label.startswith(p[0]+"<br>"):
                        self.assertNotIn("Casos/100k:",label)
        self.assertEqual(len(self.at.checkbox),0)

if __name__=="__main__":
    unittest.main()
