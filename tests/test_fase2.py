import sys
import unittest
import tempfile
import duckdb
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from metricas import diario, ma7, cierre, cfr_pareada, cobertura_pasada
from modelos import pronosticar, alerta, backtest, SerieNoDisponible, evaluar_alerta

class MetricasTest(unittest.TestCase):
    def test_diario_cero_brecha_retroceso(self):
        df=pd.DataFrame({"confirmed":[10,10,30,25,29]},index=pd.to_datetime(["2020-01-01","2020-01-02","2020-01-04","2020-01-05","2020-01-06"]))
        n=diario(df,"CHL")
        self.assertEqual(n.iloc[1],0)
        self.assertTrue(n.iloc[2:5].isna().all())
        self.assertEqual(n.iloc[5],4)
        self.assertEqual(cierre(df).confirmed,29)
    def test_correccion_por_variable(self):
        df=pd.DataFrame({"confirmed":[1,4],"deaths":[0,1]},index=pd.date_range("2022-03-20",periods=2))
        self.assertEqual(diario(df,"CHL").iloc[1],3)
        self.assertTrue(pd.isna(diario(df,"CHL","deaths").iloc[1]))
    def test_vacunacion_sin_futuro(self):
        s=pd.Series([20.,40.],index=pd.to_datetime(["2021-01-10","2021-01-24"]))
        r=cobertura_pasada(s,pd.date_range("2021-01-03",periods=5,freq="W"))
        self.assertTrue(pd.isna(r.iloc[0]))
        self.assertEqual(r.iloc[2],20)
    def test_cfr_pareada(self):
        idx=pd.date_range("2020-01-01",periods=3)
        c=pd.Series([10,100,0],index=idx);d=pd.Series([1,np.nan,0],index=idx)
        self.assertEqual(cfr_pareada(c,d),10)

class ModelosTest(unittest.TestCase):
    def setUp(self):
        idx=pd.date_range("2021-09-01",periods=120)
        n=np.arange(len(idx),dtype=float)+10
        self.df=pd.DataFrame({"confirmed":n.cumsum(),"deaths":n.cumsum()/10,"poblacion":100000},index=idx)
        self.corte=idx[80]
    def fuente(self,territorio,dw=None,hasta=None):
        return self.df.loc[:hasta].copy()
    def test_no_fuga(self):
        with patch("modelos.serie_diaria",side_effect=self.fuente):
            a=pronosticar("CHL",self.corte)
            estado=alerta("CHL",self.corte)
            self.df.loc[self.df.index>self.corte,"confirmed"]+=10000000
            b=pronosticar("CHL",self.corte)
            pd.testing.assert_frame_equal(a,b)
            self.assertEqual(estado,alerta("CHL",self.corte))
            self.assertEqual(len(a),14)
            self.assertEqual(a.fecha.iloc[0],self.corte+pd.Timedelta(days=1))
    def test_verdad_no_imputada(self):
        self.df.loc[self.corte+pd.Timedelta(days=2),"confirmed"]=np.nan
        with patch("modelos.serie_diaria",side_effect=self.fuente):
            bt=backtest("CHL",[str(self.corte.date())])
        self.assertEqual(bt.evaluables.iloc[0],12)
        self.assertEqual(bt.excluidos.iloc[0],2)
    def test_sin_datos(self):
        with patch("modelos.serie_diaria",side_effect=self.fuente):
            with self.assertRaises(SerieNoDisponible): pronosticar("CHL",self.df.index[3])
            self.assertEqual(alerta("CHL",self.df.index[3])["estado"],"no_evaluable")
            with self.assertRaises(ValueError): pronosticar("CHL",self.corte,0)

class SQLCorteTest(unittest.TestCase):
    def test_corte_consulta_real(self):
        # Test against actual DuckDB, not a mocked dataframe query.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"mini.duckdb"
            idx=pd.date_range("2021-09-01",periods=90)
            df=pd.DataFrame({"pais_iso3":"CHL","fecha":idx,
                             "confirmed":np.arange(1,91,dtype=float)**2,
                             "deaths":np.arange(1,91),"poblacion":100000})
            corte=idx[65]
            with duckdb.connect(str(p)) as con:
                con.register("entrada",df)
                con.execute("CREATE TABLE v_nacional_dia AS SELECT * FROM entrada")
            def conectar(_):
                return duckdb.connect(str(p),read_only=True)
            with patch("modelos._conexion",side_effect=conectar):
                a=pronosticar("CHL",corte,14)
                al=alerta("CHL",corte)
            with duckdb.connect(str(p)) as con:
                con.execute("UPDATE v_nacional_dia SET confirmed=confirmed+999999 WHERE fecha>?",[corte])
            with patch("modelos._conexion",side_effect=conectar):
                pd.testing.assert_frame_equal(a,pronosticar("CHL",corte,14))
                self.assertEqual(al,alerta("CHL",corte))
