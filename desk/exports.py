from io import BytesIO
from zipfile import ZipFile

from django.http import HttpResponse
from docx import Document
from openpyxl import Workbook


def package(b, v):
    buf = BytesIO()
    with ZipFile(buf, "w") as out:
        doc = Document()
        doc.add_heading(b.tender.title, 0)
        doc.add_paragraph(f"{v.name} | {b.tender.reference} | Revision {b.approved}")
        for heading, body in [
            ("Cover letter", b.cover_letter),
            ("Technical proposal", b.proposal),
            ("Declarations", b.declarations),
            ("Compliance", b.compliance),
            ("Financial offer", f"Total PKR {b.revenue}"),
        ]:
            if not body:
                continue
            doc.add_heading(heading, 1)
            doc.add_paragraph(body)
        stream = BytesIO()
        doc.save(stream)
        out.writestr("proposal.docx", stream.getvalue())
        book = Workbook()
        book.active.append(
            ["Quantity", "Unit price PKR", "Total PKR", "Description", "Unit"]
        )
        for item in b.items:
            book.active.append(
                [item.quantity, item.price, item.revenue, item.description, item.unit]
            )
            for col in ["D", "E"]:
                book.active[f"{col}{book.active.max_row}"].data_type = "s"
        book.active.append(["Total", None, b.revenue])
        for col, width in zip("ABCDE", [15, 20, 20, 50, 16]):
            book.active.column_dimensions[col].width = width
        stream = BytesIO()
        book.save(stream)
        out.writestr("offer.xlsx", stream.getvalue())
    return HttpResponse(
        buf.getvalue(),
        content_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="bid-{b.id}.zip"'},
    )
