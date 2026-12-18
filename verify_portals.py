"""Local browser smoke test for a demo instance containing the public sources."""

import os

from playwright.sync_api import sync_playwright

with sync_playwright() as api:
    browser = api.chromium.launch(
        executable_path=os.getenv("CHROMIUM", "/usr/bin/chromium")
    )
    tab = browser.new_page(viewport={"width": 1440, "height": 1100})
    errors = []
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.goto("http://127.0.0.1:3000/")
    tab.wait_for_selector(".portals a")
    assert tab.locator(".portals a").count() == 6
    print("Sources marked delayed:", tab.locator(".portals .delayed").all_inner_texts())
    assert "DEMO-" not in tab.locator(".table").inner_text()
    tab.evaluate("document.fonts.ready")
    tab.screenshot(path="docs/live-dashboard.png")
    tab.evaluate("document.querySelector('.table').setAttribute('data-old','1')")
    with tab.expect_response(lambda res: res.request.resource_type == "fetch"):
        tab.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    tab.wait_for_selector("[data-old]", state="detached")
    tab.locator("select[name=range]").select_option("7")
    tab.wait_for_url("**/?range=7")
    assert tab.locator(".chart circle").count() == 7
    for code in ["FED", "PB", "KP", "BA", "SB", "SP"]:
        tab.locator(f'.portals a[href*="portal={code}"]').click()
        assert tab.locator("select[name=portal]").input_value() == code
        count = tab.locator(".table h2").inner_text()
        tab.locator(".subject").first.click()
        assert code + "-" in tab.locator("article").first.inner_text()
        url = tab.get_by_role("link", name="Original notice").get_attribute("href")
        assert url and url.startswith("https://")
        if code == "SB":
            assert url.startswith("https://www.sindhbank.com.pk/")
        if code == "SP":
            assert url.startswith("https://sindhpolice.gov.pk/storage/tenders/")
        print(code, count)
        tab.go_back()
    tab.locator('.coverage a[href*="portal=SD"]').click()
    assert tab.locator("select[name=state]").input_value() == "Closed"
    assert "Sindh archive only" in tab.locator("p.notice").first.inner_text()
    assert not tab.locator("td .open").count()
    assert not errors, errors
