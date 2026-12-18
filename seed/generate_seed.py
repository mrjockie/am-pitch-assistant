"""Generate the dummy sales toolkits used for demos and tests.

ALL PRODUCTS, FIGURES, PRICES AND CLIENTS HERE ARE FICTIONAL. They exist only to exercise the pipeline.
Run:  python seed/generate_seed.py   (writes seed/toolkits/*)
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).parent / "toolkits"
DISCLAIMER = "DUMMY DATA - fictional product for demo purposes only."


# ------------------------------------------------------------------ 1. TelcoScore (PDF, English)
TELCOSCORE = [
    ("TelcoScore - Telco Credit Scoring API", [
        "Sales Toolkit v2.1 - Data Solution & Digital Financial Services",
        DISCLAIMER,
        "TelcoScore is a credit scoring API that turns consented telco behaviour data into a risk score for lenders. "
        "It helps banks, multifinance companies and fintech lenders assess applicants who have little or no credit bureau history (thin-file and new-to-credit customers).",
    ]),
    ("Problems we solve", [
        "- High rejection rate for thin-file applicants because bureau data is missing.",
        "- Rising non-performing loans (NPL) in unsecured and paylater portfolios.",
        "- Slow manual verification that increases cost per approved loan.",
        "- Fraudulent applications using numbers that were activated only days before applying.",
    ]),
    ("How it works", [
        "1. The lender sends the applicant's mobile number and a consent token (OTP-based consent captured by the lender's app).",
        "2. TelcoScore computes more than 200 behavioural features: SIM tenure, top-up and payment regularity, data usage patterns, "
        "device stability, and mobility stability. No call content or SMS content is ever used.",
        "3. The API returns a score from 300 to 850, a risk band (A to E) and up to five reason codes within 300 milliseconds (p95).",
        "Integration: REST API with JSON, OAuth2 client credentials, sandbox available in 1 day. Batch scoring by SFTP is also available for portfolio reviews.",
    ]),
    ("Business impact (from pilot results)", [
        "- In a 2025 pilot with a multifinance partner (anonymised), adding TelcoScore to the bureau score improved the Gini coefficient from 0.38 to 0.47.",
        "- Approval rate for thin-file applicants increased by 18% at the same risk level.",
        "- 30+ days past due (DPD30) rate fell by 12% in the first 6 months for the scored segment.",
        "- Average decision time reduced from 2 days to under 5 minutes when combined with automated underwriting.",
    ]),
    ("Data privacy and compliance", [
        "- Consent-based: every request needs an explicit customer consent token; consent logs are kept for audit.",
        "- Compliant with Indonesia's Personal Data Protection Law (UU PDP No. 27/2022) and OJK guidance on alternative credit scoring.",
        "- Raw telco data never leaves Telkomsel; only the score, band and reason codes are returned.",
        "- ISO 27001 certified data processing environment.",
    ]),
    ("Target customers and personas", [
        "Industries: Banking, Multifinance, Fintech lending, Paylater providers, Insurance (underwriting).",
        "Personas: CRO and Head of Risk (risk reduction), Head of Consumer Lending (growth), CIO/CTO (fast API integration).",
        "Reference: anonymised multifinance pilot only. Named references must be confirmed with the product team before sharing.",
    ]),
    ("Commercial model", [
        "- Pay-per-hit pricing with volume tiers (see the TelcoScore commercial sheet).",
        "- Monthly minimum commitment available for enterprise contracts.",
        "- Free proof-of-concept (PoC) on up to 10,000 historical records for retro-scoring.",
    ]),
    ("Implementation roadmap", [
        "Phase 1 - PoC (4 weeks): retro-scoring on historical applications, measure Gini uplift.",
        "Phase 2 - Pilot (8 weeks): live API on one product line with champion/challenger setup.",
        "Phase 3 - Scale: roll out to all unsecured products, add monitoring dashboard.",
    ]),
]


def build_telcoscore_pdf(path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    for title, paras in TELCOSCORE:
        page = doc.new_page(width=595, height=842)
        y = 60
        page.insert_text((50, y), title, fontsize=18, fontname="helv")
        y += 36
        for p in paras:
            rect = pymupdf.Rect(50, y, 545, y + 200)
            used = page.insert_textbox(rect, p, fontsize=11, fontname="helv")
            height = 200 - used if used >= 0 else 200
            y += max(18, height) + 10
        page.insert_text((50, 815), DISCLAIMER, fontsize=8, fontname="helv", color=(0.5, 0.5, 0.5))
    doc.save(path)


# ------------------------------------------------------------------ 2. LokaSight (PPTX, Bahasa Indonesia)
LOKASIGHT = [
    ("LokaSight - Location & Mobility Insight", ["Sales Toolkit 2026 | Data Solution", DISCLAIMER]),
    ("Tantangan klien", [
        "Pemilihan lokasi cabang atau toko masih berdasarkan intuisi",
        "Tidak ada data kepadatan dan pergerakan orang yang akurat dan terkini",
        "Survei lapangan mahal dan cepat usang",
        "Pemerintah daerah sulit merencanakan transportasi dan tata ruang",
    ]),
    ("Apa itu LokaSight?", [
        "Platform insight lokasi berbasis data jaringan seluler yang teragregasi dan dianonimkan",
        "Kepadatan populasi per grid 250m x 250m, diperbarui setiap minggu",
        "Analisis asal-tujuan (origin-destination) dan pola pergerakan harian",
        "Profil demografi agregat: rentang usia, kelas ekonomi (estimasi), segmen digital",
        "Akses melalui dashboard web dan API",
    ]),
    ("Use case utama", [
        "Retail & F&B: pemilihan lokasi toko baru dan analisis catchment area",
        "Perbankan: optimasi jaringan kantor cabang dan ATM",
        "Properti: studi kelayakan kawasan",
        "Pemerintah: perencanaan transportasi publik dan pemantauan arus mudik",
        "Pariwisata: pengukuran jumlah dan asal wisatawan",
    ]),
    ("Dampak bisnis", [
        "Pilot ritel modern (anonim): akurasi prediksi omzet toko baru naik 22%",
        "Waktu studi lokasi turun dari 6 minggu menjadi 1 minggu",
        "Biaya survei lapangan berkurang hingga 60%",
    ]),
    ("Privasi data", [
        "Hanya data agregat: setiap sel minimal 50 pelanggan (k-anonymity k=50)",
        "Tidak ada data individu atau nomor telepon yang dibagikan",
        "Sesuai UU PDP No. 27/2022",
    ]),
    ("Model komersial", [
        "Langganan dashboard tahunan per wilayah (kota/kabupaten)",
        "Paket studi lokasi satu kali (per proyek)",
        "Harga API berdasarkan jumlah panggilan - konfirmasi ke tim produk",
    ]),
]


def build_lokasight_pptx(path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for i, (title, bullets) in enumerate(LOKASIGHT):
        if i == 0:
            s = prs.slides.add_slide(prs.slide_layouts[0])
            s.shapes.title.text = title
            s.placeholders[1].text = "\n".join(bullets)
            continue
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        body = s.placeholders[1].text_frame
        body.text = bullets[0]
        for b in bullets[1:]:
            body.add_paragraph().text = b
        s.notes_slide.notes_text_frame.text = f"Catatan presenter: tekankan '{bullets[0]}'."
    # a slide with a table
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Paket LokaSight"
    rows = [("Paket", "Cakupan", "Pembaruan"), ("Basic", "1 kota", "Bulanan"), ("Pro", "5 kota", "Mingguan"), ("Enterprise", "Nasional", "Mingguan + API")]
    table = s.shapes.add_table(len(rows), 3, Inches(1), Inches(1.8), Inches(10), Inches(2.5)).table
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            table.cell(r, c).text = val
            table.cell(r, c).text_frame.paragraphs[0].runs[0].font.size = Pt(16)
    prs.save(path)


# ------------------------------------------------------------------ 3. VeriFi Identity (DOCX, English)
VERIFI = [
    ("VeriFi Identity - Telco Verification API", None),
    (None, DISCLAIMER),
    ("Overview", "VeriFi Identity helps banks, e-wallets and digital platforms verify that a mobile number really belongs to the "
                 "applicant and has not been hijacked. It reduces account takeover and onboarding fraud without adding friction for genuine customers."),
    ("Key capabilities", None),
    (None, "- Number-Name Match: confirms whether the name given by the applicant matches the registered subscriber name (match score 0-100)."),
    (None, "- SIM Swap Check: tells whether the SIM card was changed in the last 1, 7 or 30 days."),
    (None, "- Number Recycling Check: detects whether the number was disconnected and reassigned to a new owner since a given date."),
    (None, "- Device Change Signal: flags a recent change of handset linked to the number."),
    (None, "- Active Status & Tenure: number is active, prepaid or postpaid, and tenure band."),
    ("Use cases", None),
    (None, "- Digital account opening (eKYC) for banks and e-wallets."),
    (None, "- Preventing OTP interception and account takeover before high-value transactions."),
    (None, "- Cleaning customer databases: reduce database decay by detecting recycled numbers before sending OTPs or marketing."),
    ("Results", "In an anonymised e-wallet deployment, account takeover cases linked to SIM swap fell by 35% within three months. "
                "False-positive friction affected less than 0.5% of genuine transactions."),
    ("Integration", "REST API, average latency 150 ms. Available as single calls or a combined 'Verify Bundle' call. Sandbox access within 2 working days."),
    ("Pricing", None),
    ("TABLE", [("Check", "Pricing basis"), ("Number-Name Match", "Per hit"), ("SIM Swap Check", "Per hit"),
               ("Verify Bundle (all checks)", "Per hit, bundle discount"), ("Volume above 1 million/month", "To be confirmed with product team")]),
    ("Compliance", "Only verification results are returned (yes/no, scores, dates). No personal data is disclosed. "
                   "Requires customer consent captured by the client. Aligned with UU PDP and Bank Indonesia / OJK anti-fraud expectations."),
    ("Target personas", "Head of Fraud, CRO, Head of Digital Banking, CIO/CTO, Head of Customer Onboarding."),
]


def build_verifi_docx(path: Path) -> None:
    import docx

    d = docx.Document()
    for heading, text in VERIFI:
        if heading == "TABLE":
            t = d.add_table(rows=len(text), cols=2)
            t.style = "Table Grid"
            for r, (a, b) in enumerate(text):
                t.cell(r, 0).text, t.cell(r, 1).text = a, b
            continue
        if heading:
            d.add_heading(heading, level=0 if heading.startswith("VeriFi") else 1)
        if text:
            d.add_paragraph(text)
    d.save(path)


# ------------------------------------------------------------------ 4. SMSBank Connect (PDF, Bahasa Indonesia)
SMSBANK = [
    ("SMSBank Connect - Gateway SMS Banking & OTP", [
        "Toolkit Penjualan 2026 - Digital Financial Services",
        DISCLAIMER,
        "SMSBank Connect adalah layanan gateway SMS untuk bank dan lembaga keuangan: SMS banking dua arah, OTP, dan notifikasi transaksi.",
    ]),
    ("Masalah yang diselesaikan", [
        "- Tingkat keberhasilan pengiriman OTP rendah sehingga transaksi gagal dan nasabah kecewa.",
        "- Biaya SMS tinggi karena melalui banyak agregator.",
        "- Nasabah di daerah dengan internet terbatas tidak bisa memakai mobile banking.",
    ]),
    ("Fitur", [
        "- Koneksi langsung ke jaringan Telkomsel (direct connection), tingkat keberhasilan pengiriman 99,5%.",
        "- OTP dengan prioritas tinggi, rata-rata terkirim di bawah 5 detik.",
        "- SMS banking dua arah (cek saldo, transfer, pembayaran) dengan short code khusus.",
        "- Sender ID terdaftar untuk mencegah SMS palsu (anti-spoofing).",
        "- Dashboard laporan pengiriman secara real-time.",
    ]),
    ("Dampak bisnis", [
        "- Bank daerah (anonim): transaksi gagal karena OTP turun 40% setelah migrasi ke direct connection.",
        "- Penghematan biaya SMS hingga 20% dibanding agregator.",
    ]),
    ("Model komersial dan target", [
        "- Harga per SMS dengan tier volume; paket bundling OTP + notifikasi.",
        "- Target: Bank BUMN, bank daerah (BPD), BPR, koperasi simpan pinjam, multifinance, fintech.",
        "- Persona: Head of Digital Banking, Head of Operations, CIO/CTO.",
    ]),
]


def build_smsbank_pdf(path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    for title, paras in SMSBANK:
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 60), title, fontsize=18, fontname="helv")
        y = 96
        for p in paras:
            rect = pymupdf.Rect(50, y, 545, y + 200)
            used = page.insert_textbox(rect, p, fontsize=11, fontname="helv")
            y += max(18, 200 - used if used >= 0 else 200) + 10
        page.insert_text((50, 815), DISCLAIMER, fontsize=8, fontname="helv", color=(0.5, 0.5, 0.5))
    doc.save(path)


# ------------------------------------------------------------------ 5. TelcoScore commercial sheet (XLSX)
def build_telcoscore_xlsx(path: Path) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pricing tiers"
    ws.append(["TelcoScore commercial model - ILLUSTRATIVE, FICTIONAL PRICES (" + DISCLAIMER + ")"])
    ws.append([])
    ws.append(["Tier", "Monthly hits from", "Monthly hits to", "Price per hit (IDR)", "Notes"])
    ws.append(["Starter", 1, 50000, 2500, "No minimum commitment"])
    ws.append(["Growth", 50001, 500000, 1800, "Monthly minimum IDR 50 million"])
    ws.append(["Enterprise", 500001, None, 1200, "Annual contract; SLA 99.9%"])
    ws2 = wb.create_sheet("Options")
    ws2.append(["Option", "Description", "Commercial basis"])
    ws2.append(["Batch retro-scoring", "Score historical portfolio by SFTP", "Per record, PoC up to 10,000 records free"])
    ws2.append(["Reason codes", "Up to 5 reason codes per score", "Included"])
    ws2.append(["Monitoring dashboard", "Score distribution and drift monitoring", "To be confirmed with product team"])
    wb.save(path)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    build_telcoscore_pdf(OUT / "TelcoScore_Sales_Toolkit_v2.1.pdf")
    build_lokasight_pptx(OUT / "LokaSight_Sales_Toolkit_2026.pptx")
    build_verifi_docx(OUT / "VeriFi_Identity_Toolkit.docx")
    build_smsbank_pdf(OUT / "SMSBank_Connect_Toolkit_2026.pdf")
    build_telcoscore_xlsx(OUT / "TelcoScore_Commercial_Model.xlsx")
    print(f"Wrote seed toolkits to {OUT}")


if __name__ == "__main__":
    main()
