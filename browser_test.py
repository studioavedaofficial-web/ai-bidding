"""Run against a local development server with DEMO=1."""

import os

from playwright.sync_api import sync_playwright

with sync_playwright() as driver:
    browser = driver.chromium.launch(
        executable_path=os.getenv("CHROMIUM", "/usr/bin/chromium")
    )
    p = browser.new_page()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    for width in (390, 768, 1360):
        p.set_viewport_size({"width": width, "height": 940})
        for path in [
            "",
            "tenders",
            "saved",
            "products",
            "vault",
            "contracts",
            "analytics",
            "settings",
            "alerts",
            "bids",
            "bids/new",
            "tenders/new",
            "company",
            "security",
            "billing",
            "register",
            "login",
            "profile",
            "products/new",
            "contracts/new",
            "vault/new",
        ]:
            response = p.goto("http://127.0.0.1:3000/" + (path + "/" if path else ""))
            assert response and response.status == 200, (path, response)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                width,
                path,
            )
        print(width, "passed")
    p.goto("http://127.0.0.1:3000/")
    p.locator('[name="range"]').select_option("7")
    p.wait_for_url("**/?range=7")
    assert p.locator(".chart circle").count() == 7
    p.locator(".subject").first.click()
    p.get_by_text("Generate analysis report").click()
    p.get_by_text("Bid recommendation").wait_for()
    p.go_back()
    p.get_by_text("Prepare bid").click()
    for name, value in dict(
        sale="120", purchase="100", proposal="Sample", compliance="Pending review"
    ).items():
        p.locator(f'[name="{name}"]').fill(value)
    p.get_by_text("Save changes").click()
    p.get_by_text("Internal pricing").wait_for()
    assert "Profit 20" in p.locator(".internal").inner_text()
    p.locator("input[type=checkbox]").check()
    p.get_by_text("Approve for export").click()
    with p.expect_download() as result:
        p.get_by_text("Download DOCX").click()
    assert result.value.suggested_filename.endswith(".zip")
    assert not errors, errors
    print("Review and export passed")
