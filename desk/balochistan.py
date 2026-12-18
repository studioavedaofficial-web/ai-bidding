"""Read the BPPRA public Active Tenders grid using only the visible controls."""

import os
import re
import time

from lxml import html

from .portals import PORTALS, parse

# Use the displayed range rather than counting rows. The portal sometimes
# returns fewer than 100 visible tenders in a 100-record window.
READY = r"""({start, size}) => {
    const label=document.querySelector('h5.dropdown-toggle small');
    const text=document.body.innerText.replace(/\s+/g, ' ');
    const match=text.match(/Showing (\d+) to (\d+) of (\d+) entries .*?Total Pages:\s*(\d+)/);
    if (!label || label.textContent.trim()!=='Active Tenders' || !match) return false;
    const [,from,to,total,pages]=match.map(Number);
    if (from!==start || pages!==Math.ceil(total/size)) return false;
    const grid=document.querySelector('tr.tender-row-main')?.closest('table');
    if (!grid || !grid.querySelectorAll('tr.tender-row-main').length) return false;
    return {pages,total,table:grid.outerHTML};
}"""


def read_grid(page, spacing):
    page.set_default_timeout(45000)
    response = page.goto(PORTALS["BA"][1], wait_until="domcontentloaded")
    if not response or response.status != 200 or page.url != PORTALS["BA"][1]:
        raise ValueError("BPPRA listing navigation failed")
    # Blazor binds its controls after the static HTML is visible.
    page.locator('select[title="Record Per Page"]').wait_for()
    page.locator("#spinner.show").wait_for(state="hidden")
    page.wait_for_timeout(5000)
    option = page.get_by_text("Active Tenders", exact=True).first
    for _ in range(3):
        if option.is_visible():
            break
        page.get_by_text("All Tenders", exact=True).filter(visible=True).first.click(
            timeout=6000
        )
        page.wait_for_timeout(1500)
    option.click(timeout=6000)
    initial = page.wait_for_function(READY, arg={"start": 1, "size": 10}).json_value()
    size = 100 if initial["total"] > 100 else 10
    delay = int(max(2, spacing) * 1000)
    if size == 100:
        page.wait_for_timeout(delay)
        page.locator('select[title="Record Per Page"]').select_option("100")
        # BPPRA only applies the new page size after a page link is clicked.
        # Load window 2 first and then return to window 1 for the initial 100.
        order = [2, 1, *range(3, 41)]
    else:
        order = list(range(1, 41))
    seen: set[str] = set()
    deadline = time.monotonic() + 540
    pages = initial["pages"]
    for index in order:
        if index > pages:
            return
        if time.monotonic() > deadline:
            break
        if index == 1 and size == 10:
            result = initial
        else:
            page.wait_for_timeout(delay)
            button = page.locator("a.page-link").filter(
                has_text=re.compile(f"^{index}$")
            )
            if not button.count():
                button = page.locator("li.active + li a.page-link")
            button.first.click(timeout=15000)
            result = page.wait_for_function(
                READY, arg={"start": (index - 1) * size + 1, "size": size}
            ).json_value()
        pages = result["pages"]
        doc = html.fromstring(result["table"])
        rows, failed = parse("BA", doc)
        keys = {r["reference"] for r in rows}
        if not keys.difference(seen):
            raise ValueError("BPPRA returned the same page twice")
        seen.update(keys)
        yield rows, failed
    if pages <= 40 and time.monotonic() <= deadline:
        return
    raise ValueError("BPPRA active grid exceeded scan budget")


def interactive_pages(spacing):
    # End the sync Playwright event loop before the caller writes via the Django ORM.
    from playwright.sync_api import sync_playwright

    batches = []
    error = None
    try:
        with sync_playwright() as api:
            browser = api.chromium.launch(
                executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k
                    in {
                        "PATH",
                        "HOME",
                        "LANG",
                        "TMPDIR",
                        "XDG_RUNTIME_DIR",
                        "SSL_CERT_FILE",
                        "http_proxy",
                        "https_proxy",
                        "no_proxy",
                        "HTTP_PROXY",
                        "HTTPS_PROXY",
                        "NO_PROXY",
                    }
                },
            )
            page = browser.new_page(accept_downloads=False)
            try:
                for batch in read_grid(page, spacing):
                    batches.append(batch)
            finally:
                browser.close()
    except Exception as exc:
        error = exc
    yield from batches
    if error:
        raise ValueError(
            f"BPPRA interactive page {len(batches) + 1} failed ({type(error).__name__})"
        ) from error
