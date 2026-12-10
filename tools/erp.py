"""The market risk premium for every CAPM projection: ONE series, read from one file.

Source: Aswath Damodaran (NYU Stern), implied equity risk premium by month, ERPbymonth.xlsx
(https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx), sheet 1, column
"ERP (T12 m with sustainable payout)": the series his home page quotes as its headline ("Trailing 12
month, with adjusted payout"; Dec 1, 2026 = 4.62% in both places). Each row is the start of a month;
a projection dated D uses the newest row on or before D. The workbook uses Excel's 1904 date system.

Other columns in the same sheet are different definitions and are NOT used, for example
"ERP (T12m)" and "ERP (T12m) with adj riskfree rate" (the latter reads 4.31% for Sept 1, 2026).
"""
import datetime
import io
import re
import urllib.request
import zipfile
from decimal import Decimal

URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
COLUMN = "ERP (T12 m with sustainable payout)"


def read_rows(xlsx_bytes):
    """[(month_start ISO date, {column name: raw cell text})] from the workbook's first sheet."""
    z = zipfile.ZipFile(io.BytesIO(xlsx_bytes))
    strs = ["".join(re.findall(r"<t[^>]*>([^<]*)</t>", x))
            for x in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
    base = datetime.date(1904, 1, 1) if 'date1904="1"' in z.read("xl/workbook.xml").decode() else datetime.date(1899, 12, 30)
    rows = re.findall(r"<row [^>]*>(.*?)</row>", z.read("xl/worksheets/sheet1.xml").decode(), re.S)

    def cells(r):
        out = {}
        for c, a, v in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(?:<f[^>]*>[^<]*</f>|<f[^>]*/>)?(?:<v>([^<]*)</v>)?</c>)', r):
            out[c] = strs[int(v)] if 't="s"' in a and v else v
        return out
    head = {k: v.replace("&amp;", "&") for k, v in cells(rows[0]).items()}
    out = []
    for r in rows[1:]:
        c = cells(r)
        try:
            d = base + datetime.timedelta(days=float(c["A"]))
        except (KeyError, ValueError):
            continue
        out.append((d.isoformat(), {head.get(k, k): v for k, v in c.items()}))
    return out


def premium_on(day, xlsx_bytes=None):
    """{"value", "date", "series", "column", "source", "source_url"} for the newest month start on or before `day`."""
    if xlsx_bytes is None:
        xlsx_bytes = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()
    rows = [(d, c) for d, c in read_rows(xlsx_bytes) if d <= day and c.get(COLUMN)]
    if not rows:
        raise SystemExit(f"no {COLUMN} row on or before {day} in ERPbymonth.xlsx")
    d, c = rows[-1]
    return {"value": str(Decimal(c[COLUMN]).quantize(Decimal("1e-4"))), "date": d,
            "series": "Implied equity risk premium, US, start of month", "column": COLUMN,
            "source": "Aswath Damodaran, NYU Stern, implied ERP by month (ERPbymonth.xlsx)", "source_url": URL}
