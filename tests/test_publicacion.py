import sys
import unittest
from pathlib import Path
import pandas as pd
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from publicacion import publicar_corte,poblacion_protegida,conteo_publico,motivo_reserva

class PublicacionTest(unittest.TestCase):
    def test_limites(self):
        for p in [None,pd.NA,np.nan,0,4999,float("inf")]:
            self.assertTrue(poblacion_protegida(p))
        self.assertFalse(poblacion_protegida(5000))
        self.assertEqual(conteo_publico(np.nan),"Sin dato")
        self.assertEqual(conteo_publico(3,True),"Reservado")

    def test_derivados_y_complementaria(self):
        d=pd.DataFrame({"territorio":["pequeno","desconocido","complemento","grande"],
                        "fecha":pd.Timestamp("2022-01-01"),"lat":1.,"long":2.,
                        "poblacion":[4999,np.nan,100000,5000],
                        "confirmed":[3,4,12345,3],"deaths":[1,2,333,0],
                        "raw":[3,4,12345,3]})
        p=publicar_corte(d,("complemento",))
        self.assertTrue(p.iloc[:3][["confirmed","deaths","casos_100k","muertes_100k"]].isna().all().all())
        self.assertNotIn("raw",p.columns)
        self.assertEqual(p.loc[0,"casos_publicos"],"<5")
        self.assertEqual(p.loc[1,"muertes_publicas"],"<5")
        self.assertEqual(p.loc[2,"casos_publicos"],"Reservado")
        self.assertEqual(p.loc[3,"casos_100k"],60)
        self.assertEqual(p.loc[3,"muertes_100k"],0)
        self.assertEqual(p.loc[2,"reserva"],"Reserva complementaria")
        self.assertEqual(d.loc[0,"confirmed"],3)
