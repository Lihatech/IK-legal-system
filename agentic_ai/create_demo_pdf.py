"""Create a fictional, readable one-page fixture for the document demo."""
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def main():
    root = Path(__file__).resolve().parent.parent
    target = root / "output" / "pdf" / "Demo_Service_Agreement.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="DemoTitle", fontName="Helvetica-Bold", fontSize=23, leading=29, textColor=colors.HexColor("#17365d"), spaceAfter=12))
    styles["BodyText"].leading = 16
    styles["Heading2"].textColor = colors.HexColor("#17365d")
    items = [Paragraph("Service Agreement", styles["DemoTitle"]), Paragraph("FICTIONAL DEMO DOCUMENT - NOT A SIGNED AGREEMENT", styles["Heading3"]), Spacer(1,16)]
    rows = [["Provider", "Example Digital Services"], ["Client", "Sample Retail Company"], ["Start date", "1 December 2026"], ["End date", "30 November 2027"], ["Duration", "12 months"]]
    table = Table(rows, colWidths=[125,350], hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0,0),(0,-1), colors.HexColor("#eaf0f7")), ("FONTNAME",(0,0),(0,-1),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,-1),10),("TOPPADDING",(0,0),(-1,-1),9),("BOTTOMPADDING",(0,0),(-1,-1),9),("GRID",(0,0),(-1,-1),.4, colors.HexColor("#d4deeb"))]))
    items += [table, Spacer(1,20)]
    sections = [
        ("1. Services", "The provider will perform website maintenance and deliver one written service report each month. The client will provide access to its website and review each monthly report."),
        ("2. Fee and payment", "The service fee is INR 15,000 per month. The client must pay each invoice within 15 calendar days after receiving it. No annual lump-sum fee is stated in this document."),
        ("3. Ending the arrangement", "Either party may end the arrangement by giving the other party 30 days of written notice."),
    ]
    for heading, body in sections:
        items += [Paragraph(heading,styles["Heading2"]),Paragraph(body,styles["BodyText"]),Spacer(1,9)]
    items += [Spacer(1,14),Paragraph("This document contains invented organizations and terms for software testing only. It contains no signatures or real client data.", styles["Italic"])]
    def footer(canvas, doc):
        canvas.setFont("Helvetica",9)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(60,35,"Judicial Insight Engine - document assistant demonstration")
        canvas.drawRightString(A4[0]-60,35,"Page 1")
    SimpleDocTemplate(str(target),pagesize=A4,rightMargin=60,leftMargin=60,topMargin=45,bottomMargin=55).build(items,onFirstPage=footer)
    preview = root / "tmp" / "pdfs" / "demo_agreement.png"
    preview.parent.mkdir(parents=True,exist_ok=True)
    from pypdf import PdfReader
    if len(PdfReader(target).pages) != 1:
        raise RuntimeError("Demo must fit on one page")
    import shutil, subprocess
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-singlefile", "-scale-to", "1200", "-png", str(target), str(preview.with_suffix(""))], check=True)
    else:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(str(target)) as pdf:
            pdf[0].render(scale=1.4).to_pil().save(preview)
    print(target)
    print(preview)


if __name__ == "__main__":
    main()
