"""Turn the UCI Online Retail workbook into one row per invoice.

The workbook (data/raw/online_retail.zip -> "Online Retail.xlsx") has one row per line item:
InvoiceNo, StockCode, Description, Quantity, InvoiceDate, UnitPrice, CustomerID, Country.
We read it with the standard library only (an .xlsx file is a zip of XML parts) and aggregate
line items into invoices. Invoices starting with "C" are cancellations: they become a separate
refund stream. Rows without a CustomerID are guest checkouts and are dropped, because every
event in the generated stream needs a customer to hash.

Output: data/invoices.csv with columns
  invoice, kind (order|refund), ts (unix seconds, UK time treated as UTC), total (GBP, >0),
  lines, customer, country
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL_EPOCH = dt.datetime(1899, 12, 30)


def _shared_strings(xlsx: zipfile.ZipFile) -> list[str]:
    out: list[str] = []
    with xlsx.open("xl/sharedStrings.xml") as fh:
        for _, el in ET.iterparse(fh, events=("end",)):
            if el.tag == NS + "si":
                out.append("".join(t.text or "" for t in el.iter(NS + "t")))
                el.clear()
    return out


def _rows(xlsx: zipfile.ZipFile, strings: list[str]):
    """Yield dicts keyed by column letter for every data row."""
    with xlsx.open("xl/worksheets/sheet1.xml") as fh:
        for _, el in ET.iterparse(fh, events=("end",)):
            if el.tag != NS + "row":
                continue
            row: dict[str, str] = {}
            for c in el.iter(NS + "c"):
                ref = c.get("r", "")
                col = "".join(ch for ch in ref if ch.isalpha())
                v = c.find(NS + "v")
                if v is None or v.text is None:
                    continue
                row[col] = strings[int(v.text)] if c.get("t") == "s" else v.text
            el.clear()
            yield row


def excel_to_unix(serial: float) -> int:
    t = EXCEL_EPOCH + dt.timedelta(days=serial)
    # Minute precision in the source; round away float noise.
    t = t.replace(second=0, microsecond=0) + dt.timedelta(minutes=round(t.second / 60))
    return int(t.replace(tzinfo=dt.timezone.utc).timestamp())


def aggregate(zip_path: Path) -> list[dict]:
    with zipfile.ZipFile(zip_path) as outer:
        name = next(n for n in outer.namelist() if n.endswith(".xlsx"))
        inner_bytes = outer.read(name)
    invoices: dict[str, dict] = {}
    with zipfile.ZipFile(io.BytesIO(inner_bytes)) as xlsx:
        strings = _shared_strings(xlsx)
        for i, row in enumerate(_rows(xlsx, strings)):
            if i == 0:
                continue  # header
            inv = row.get("A", "").strip()
            cust = row.get("G")
            if not inv or not cust:
                continue
            qty = float(row.get("D", "0"))
            price = float(row.get("F", "0"))
            rec = invoices.get(inv)
            if rec is None:
                rec = invoices[inv] = {
                    "invoice": inv,
                    "kind": "refund" if inv.startswith("C") else "order",
                    "ts": excel_to_unix(float(row["E"])),
                    "total": 0.0,
                    "lines": 0,
                    "customer": str(int(float(cust))),
                    "country": row.get("H", ""),
                }
            rec["total"] += qty * price
            rec["lines"] += 1
    out = []
    for rec in invoices.values():
        rec["total"] = round(abs(rec["total"]), 2)
        if rec["total"] <= 0:
            continue  # zero-value adjustments
        out.append(rec)
    out.sort(key=lambda r: (r["ts"], r["invoice"]))
    return out


def main(argv: list[str]) -> int:
    src = Path(argv[1] if len(argv) > 1 else "data/raw/online_retail.zip")
    dst = Path(argv[2] if len(argv) > 2 else "data/invoices.csv")
    rows = aggregate(src)
    with dst.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["invoice", "kind", "ts", "total", "lines", "customer", "country"])
        w.writeheader()
        w.writerows(rows)
    n_orders = sum(r["kind"] == "order" for r in rows)
    print(f"wrote {dst}: {n_orders} orders, {len(rows) - n_orders} refunds")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
