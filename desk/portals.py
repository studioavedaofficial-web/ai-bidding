"""Anonymous listing readers for fixed public sources."""

import hashlib
import json
import re
import time
from datetime import datetime, timedelta
from decimal import Decimal
from html import unescape
from urllib.parse import quote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from django.utils.timezone import localdate
from lxml import html

PORTALS = {
    "FED": ("Federal PPRA", "https://epms.ppra.gov.pk/public/tenders/active-tenders"),
    "PB": ("Punjab PPRA", "https://eproc.punjab.gov.pk/Admin_Tender_Search.aspx"),
    "KP": ("KP PPRA", "https://kppra.gov.pk/activetenders"),
    "SD": ("Sindh PPRA", "http://e.pprasindh.gov.pk/tenderlst"),
    "BA": ("Balochistan PPRA", "https://bpptwo.vdc.services:5451/Tenders"),
    "SB": ("Sindh Bank", "https://www.sindhbank.com.pk/tenders/"),
    "SP": ("Sindh Police", "https://sindhpolice.gov.pk/tenders"),
}


def clean(value):
    return " ".join((value if isinstance(value, str) else value.text_content()).split())


def first(el, path):
    values = el.xpath(path)
    return clean(values[0]) if values else ""


def link(code, href):
    base = PORTALS[code][1]
    url = urljoin(base, href)
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc
        not in {
            urlsplit(base).netloc,
            "bpptwo.vdc.services:9446" if code == "BA" else urlsplit(base).netloc,
        }
        or "\\" in url
    ):
        return base
    return url


def day(value):
    for fmt in ("%d-%b-%Y", "%d %b %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError("Invalid publication or closing date")


def clock(value):
    if not value:
        return None
    return datetime.strptime(value.upper(), "%I:%M %p").time()


def federal(r):
    cells = r.xpath("./td")
    more = r.xpath("following-sibling::tr[1]")[0]
    if more is None:
        raise ValueError("No detail row")
    info = {
        first(x, "./span[1]"): first(x, "./span[2]")
        for x in more.xpath('.//div[@class="cb-rt-grid"]/div')
    }
    ref = first(cells[2], ".//strong")
    department = first(more, './/span[contains(@class,"text-dark mt-1")]') or first(
        more, ".//strong"
    )
    return dict(
        reference=ref,
        title=first(cells[3], ".//strong"),
        department=department,
        city=first(more, ".//small").removesuffix(" - Pakistan"),
        category=info.get("Procurement Category", ""),
        industry=info.get("Sector", ""),
        procurement_type=info.get("Tender Type", ""),
        cancelled="cancel" in clean(cells[4]).lower(),
        published=day(clean(cells[5])),
        deadline=day(first(cells[6], "./strong")),
        closing_time=clock(first(cells[6], "./small")),
        source=link(
            "FED", first(cells[7], './/a[contains(@href,"tender-details")]/@href')
        ),
    )


def punjab(r):
    cells = r.xpath("./td")
    kind, title, category, start, end, dept, status = map(clean, cells[:7])
    href = first(cells[7], ".//a/@href") or first(cells[8], ".//a/@href")
    # The public grid has no displayed tender number. Use the notice file as identity.
    identity = href or "|".join((dept, title, start, kind))
    ref = hashlib.sha256(identity.encode()).hexdigest()[:24]
    return dict(
        reference=ref,
        title=title,
        department=dept,
        city="",
        province="Punjab",
        category=category,
        procurement_type=kind,
        published=day(start),
        deadline=day(end),
        source=link("PB", href),
        cancelled="cancel" in (kind + status).lower(),
    )


def khyber(r):
    cells = r.xpath("./td")
    ref, title, dept, start, end = map(clean, cells[:5])
    return dict(
        reference=ref,
        title=title,
        department=dept,
        city="",
        province="Khyber Pakhtunkhwa",
        category="",
        published=day(start),
        deadline=day(end),
        source=link("KP", first(cells[5], ".//a/@href")),
    )


def balochistan(r):
    cells = r.xpath("./td")
    a = cells[1].xpath('.//a[contains(@class,"td-title-link")]')[0]
    date_cell = r.xpath("following-sibling::tr[2]/td[1]")[0]
    labels = {
        clean(label).lower().replace(" ", "").rstrip(":"): first(
            label, "following-sibling::*[1][self::span]"
        )
        for label in date_cell.xpath("./b")
    }
    if not labels.get("publish") or not labels.get("deadline"):
        raise ValueError("BPPRA listing missing publication or deadline")
    end = labels["deadline"].split(maxsplit=1)
    price = re.search(r"Rs\.?\s*([\d,]+(?:\.\d+)?)", clean(cells[4]))
    return dict(
        reference=first(a, "./b"),
        title=clean(" ".join(a.xpath("./text()"))),
        department=first(cells[2], "./text()"),
        province="Balochistan",
        city=first(
            cells[2], './b[contains(.,"District")]/following-sibling::text()[1]'
        ),
        category=clean(cells[3]),
        procurement_type=first(a, "./small").strip("()"),
        published=day(labels["publish"]),
        deadline=day(end[0]),
        closing_time=clock(end[1] if len(end) > 1 else ""),
        value=Decimal(price[1].replace(",", "")) if price else Decimal(0),
        source=link(
            "BA",
            first(cells[1], './/a[@title="NIT Document"]/@href')
            or first(cells[1], ".//a[@href]/@href"),
        ),
        cancelled="cancelled" in clean(cells[1]).lower(),
    )


def bank_day(value):
    value = re.sub(r"-Sept-", "-Sep-", value, flags=re.I)
    fmt = "%d-%b-%y" if len(value.rsplit("-", 1)[-1]) == 2 else "%d-%b-%Y"
    return datetime.strptime(value, fmt).date()


def sindh_bank(row):
    cells = row.xpath("./td")
    ref, title, _, start, end = map(clean, cells[:5])
    deadline = bank_day(end)
    # Keep recently closed notices for corrections to previously open records.
    if deadline < localdate() - timedelta(days=30):
        return None
    if not re.fullmatch(r"(?:EPADS-(?:S-)?|S-)\d+", ref):
        raise ValueError("Missing SPPRA notice number")
    href = first(cells[1], ".//a/@href") or first(cells[2], ".//a/@href")
    url = link("SB", quote(href, safe="/:%"))
    return dict(
        reference=ref,
        title=title,
        department="Sindh Bank Limited",
        province="Sindh",
        published=bank_day(start),
        deadline=deadline,
        source=url if len(url) <= 200 else PORTALS["SB"][1],
        cancelled="cancel" in title.lower(),
    )


def sindh_police(row):
    # Only project the public notice fields from the website's DataTables response.
    if not isinstance(row, dict) or not str(row.get("id", "")).isdecimal():
        raise ValueError("Invalid Sindh Police notice ID")
    end = datetime.strptime(row["closing_date"], "%d-%m-%Y").date()
    if end < localdate() - timedelta(days=30):
        return None
    title = clean(unescape(row["title"]))
    unit = clean(unescape(row.get("unit") or ""))
    attachment = row.get("path") or ""
    match = re.search(
        r"""\bdata=['"](https://sindhpolice\.gov\.pk/storage/tenders/[\w.-]+\.pdf)['"]""",
        attachment,
        re.I,
    )
    return dict(
        reference=str(row["id"]),
        title=title,
        department="Sindh Police" + (f" · {unit}" if unit else ""),
        category=clean(unescape(row.get("category") or "")),
        province="Sindh",
        published=datetime.strptime(row["created_at"], "%d-%m-%Y").date(),
        deadline=end,
        source=link("SP", match[1] if match else ""),
        cancelled="cancel" in title.lower(),
    )


def sindh_archive(row):
    # This official legacy page is HTTP only. Never follow URLs from its HTML.
    def column(key):
        return first(row, f'./td[@class="column-{key}"]')

    ref = column("Serial")
    published = datetime.fromisoformat(column("advertise_date")).date()
    end = datetime.fromisoformat(column("close_date")).date()
    if not ref.isdecimal() or end >= localdate():
        raise ValueError("Only closed notices accepted from legacy HTTP")
    return dict(
        reference=ref,
        title=column("tender_title"),
        department=column("organization_name"),
        published=published,
        deadline=end,
        province="Sindh",
        procurement_type="Archive",
        source=PORTALS["SD"][1],
    )


READERS = {
    "SB": (
        '//table[@id="tenders-table"]//tr[td[4][normalize-space()] and td[5][normalize-space()]]',
        sindh_bank,
    ),
    "SD": (
        '//table[@id="tender_list"]/tbody/tr[td[@class="column-Serial"]]',
        sindh_archive,
    ),
    "FED": ('//tr[contains(@class,"cb-rt-main")]', federal),
    "PB": ('//tr[starts-with(@class,"rg") and count(td)=9 and @id]', punjab),
    "KP": ("//tr[count(td)=8 and td[1][normalize-space()]]", khyber),
    "BA": ('//tr[contains(@class,"tender-row-main")]', balochistan),
}


def parse(code, doc):
    if code == "SP":
        reader = sindh_police
        rows = doc.get("data") if isinstance(doc, dict) else None
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError("Invalid Sindh Police listing")
    else:
        selector, reader = READERS[code]
        rows = doc.xpath(selector)
    records = []
    failures = 0
    cancelled = set()
    if code == "SB":
        for notice in doc.xpath('//table[@id="tenders-table"]//tr[td[2]]'):
            if "cancel" in first(notice, "./td[2]").lower():
                cancelled.add(first(notice, "./td[1]"))
    for r in rows:
        try:
            record = reader(r)
            if record is None:
                continue
            if record["reference"] in cancelled:
                record["cancelled"] = True
            if (
                not all(record[k] for k in ("reference", "title", "department"))
                or record["deadline"] < record["published"]
            ):
                raise ValueError("Incomplete row")
            record["reference"] = code + "-" + record["reference"]
            record["category"] = record.get("category") or "Unspecified"
            record["city"] = record.get("city") or "Unspecified"
            records.append(record)
        except (IndexError, ValueError, AttributeError, KeyError, TypeError):
            failures += 1
    if not records and not (code in ("SB", "SP") and rows and not failures):
        raise ValueError("No valid tender rows")
    if code == "SB":
        # The issuer lists corrections above the original under the same NIT.
        records = list({r["reference"]: r for r in reversed(records)}.values())[::-1]
    return records, failures


class PublicReader:
    def __init__(self, code, client):
        self.code = code
        self.url = PORTALS[code][1]
        self.client = client
        self.rules = RobotFileParser()
        self.delay = 2.0
        self.last = 0.0
        self.stage = "robots.txt"

    def fetch(self, url, fields=None, robots=False):
        if not robots and not self.rules.can_fetch("BidAtlas", url):
            raise PermissionError("robots.txt disallows listing")
        # Punjab's POSTs only search or change the listing page. Never replay
        # submissions, explicit throttles or requests with a server wait time.
        attempts = 3 if self.code == "PB" else 1
        for attempt in range(attempts):
            try:
                return self._read_once(url, fields, robots)
            except httpx.HTTPStatusError as exc:
                if (
                    attempt == attempts - 1
                    or exc.response.status_code not in (502, 503, 504)
                    or "Retry-After" in exc.response.headers
                ):
                    raise
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            ):
                if attempt == attempts - 1:
                    raise
            time.sleep(5 * (2**attempt))

    def _read_once(self, url, fields, robots):
        if self.last:
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        headers = (
            {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
            if self.code == "SP" and not robots
            else {}
        )
        with self.client.stream(
            "POST" if fields else "GET", url, data=fields, headers=headers
        ) as resp:
            if robots and resp.status_code in (404, 410):
                return b""
            resp.raise_for_status()
            data = bytearray()
            for chunk in resp.iter_bytes():
                data.extend(chunk)
                if len(data) > 5_000_000:
                    raise ValueError("Oversize listing")
            return bytes(data)

    def policy(self):
        data = self.fetch(urljoin(self.url, "/robots.txt"), robots=True)
        self.rules.parse(data.decode("utf8", errors="replace").splitlines())
        delay = float(self.rules.crawl_delay("BidAtlas") or 0)
        rate = self.rules.request_rate("BidAtlas")
        self.delay = max(self.delay, delay, rate.seconds / rate.requests if rate else 0)
        if self.delay > 30:
            raise PermissionError("Manual rate review required")

    def document(self, url, fields=None):
        return html.fromstring(
            self.fetch(url, fields),
            parser=html.HTMLParser(encoding="utf-8", no_network=True),
        )

    def punjab_search(self, doc):
        fields = dict(doc.forms[0].form_values())
        today = localdate()
        for name in fields:
            if name.endswith("txtFromDate"):
                fields[name] = today.strftime("%d/%m/%Y")
            if name.endswith("txtToDate"):
                fields[name] = (today + timedelta(days=90)).strftime("%d/%m/%Y")
        fields[doc.xpath('//input[@value="Search"]/@name')[0]] = "Search"
        return self.document(self.url, fields)

    def pages(self, start=2, depth=3):
        self.policy()
        if self.code == "BA":
            from .balochistan import interactive_pages

            if not self.rules.can_fetch("BidAtlas", self.url):
                raise PermissionError("robots.txt disallows listing")
            try:
                yield from interactive_pages(self.delay)
            except (ValueError, ImportError):
                # Preserve the original public listing during a browser outage.
                yield parse("BA", self.document(self.url))
                raise
            return
        self.stage = "listing"
        if self.code == "SP":
            data = self.fetch(self.url + "?draw=1&start=0&length=100")
            yield parse("SP", json.loads(data))
            return
        doc = self.document(self.url)
        if self.code == "PB":
            self.stage = "search"
            doc = self.punjab_search(doc)
        yield parse(self.code, doc)
        if self.code in ("SD", "SB"):
            return
        if self.code == "FED":
            total = re.search(r"Page\s+1\s+of\s+([\d,]+)", clean(doc))
            if not total:
                raise ValueError("Unknown page count")
            self.total = int(total[1].replace(",", ""))
            for page in [2, *range(max(3, start), max(3, start) + depth)]:
                if page <= self.total:
                    yield parse(
                        self.code, self.document(self.url + "?page=" + str(page))
                    )
            return
        first_page = doc
        for page in range(2, depth + 2):
            self.stage = f"page {page}"
            href = first(
                first_page if self.code == "KP" else doc,
                f'//a[normalize-space(.)="{page}"]/@href',
            )
            if not href and self.code == "PB":
                # Telerik renders a forward ellipsis after each numeric page group.
                current = doc.xpath('//a[@class="rgCurrentPage"]')
                if current:
                    href = first(
                        current[0],
                        'following-sibling::a[normalize-space(.)="..."]/@href',
                    )
            if not href:
                break
            if self.code == "KP":
                if not re.fullmatch(
                    r"activetenders\.php/\?[&=a-z]*p=" + str(page), href
                ):
                    raise ValueError("Unexpected page URL")
                doc = self.document(urljoin(self.url, href))
            else:
                match = re.fullmatch(r"javascript:__doPostBack\('([\w$]+)',''\)", href)
                if not match:
                    raise ValueError("Invalid page control")
                fields = dict(doc.forms[0].form_values())
                fields.update(__EVENTTARGET=match[1], __EVENTARGUMENT="")
                doc = self.document(self.url, fields)
                if first(doc, '//a[@class="rgCurrentPage"]') != str(page):
                    raise ValueError("Page change failed")
            yield parse(self.code, doc)
