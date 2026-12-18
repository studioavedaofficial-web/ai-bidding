"""Local extraction checks using temporary synthetic PDF and Excel fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook
from playwright.sync_api import sync_playwright

from desk.intelligence import pages

with TemporaryDirectory() as folder, sync_playwright() as api:
    path = Path(folder)
    browser = api.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page()
    page.set_content("<h1>Annual maintenance contract</h1>")
    page.pdf(path=path / "text.pdf")
    assert "maintenance" in dict(pages(path / "text.pdf"))["Page 1"]
    page.set_content('<canvas width="700" height="400"></canvas>')
    page.evaluate(
        """() => {const c=document.querySelector('canvas').getContext('2d');c.font='40px sans-serif';c.fillText('Annual maintenance contract',40,100)}"""
    )
    page.pdf(path=path / "scan.pdf")
    assert "maintenance" in dict(pages(path / "scan.pdf"))["Page 1"]
    wb = Workbook()
    wb.active.append(["Qty", 10])
    wb.save(path / "table.xlsx")
    assert dict(pages(path / "table.xlsx"))["Sheet row 1"] == "Qty | 10"
    print("PDF text, OCR and Excel passed")
