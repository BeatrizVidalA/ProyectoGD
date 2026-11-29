"""Smoke test real de la interfaz sobre servidor Streamlit ya iniciado."""
from pathlib import Path
from playwright.sync_api import sync_playwright

SALIDA=Path("reports/ci-fase1/capturas")
SALIDA.mkdir(parents=True,exist_ok=True)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
    page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
    page.goto("http://localhost:8501",wait_until="domcontentloaded",timeout=90000)
    page.get_by_role("heading",name="Sala de crisis COVID-19").wait_for(timeout=90000)
    page.get_by_text("5,192,286",exact=True).wait_for(timeout=90000)
    page.screenshot(path=str(SALIDA/"01_situacion.png"),full_page=False)
    for tab,archivo in [("Mapa mundial","02_mundo.png"),("Mapa de Chile","03_chile.png")]:
        page.get_by_role("tab",name=tab,exact=True).click()
        panel=page.get_by_role("tabpanel").filter(visible=True)
        chart=panel.locator("[data-testid='stPlotlyChart']")
        chart.wait_for(timeout=90000)
        # Wait for Plotly to draw georeferenced markers (not merely an empty container).
        chart.locator(".scatterlayer .point, .scattergeo .point, .geo .point").first.wait_for(timeout=90000)
        page.screenshot(path=str(SALIDA/archivo),full_page=False)
    page.get_by_role("tab",name="Pronóstico y alerta",exact=True).click()
    page.get_by_text("No hay observaciones posteriores evaluables.",exact=True).wait_for(timeout=90000)
    page.screenshot(path=str(SALIDA/"04_pronostico_ultimo_corte.png"),full_page=False)
    browser.close()
print("Navegador: situación, mapas con marcadores y último corte sin realidad posterior OK")
