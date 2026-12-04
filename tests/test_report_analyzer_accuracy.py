import io
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, db
from models import User, seed_database
from services.report_analyzer_service import parse_biomarkers_from_text


@pytest.fixture
def report_client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    with app.app_context():
        db.create_all()
        seed_database(db)
        patient = User.query.filter_by(email="patient@example.com").first()
        c = app.test_client()
        with c.session_transaction() as sess:
            sess["user_id"] = patient.id
            sess["user_role"] = "patient"
            sess["user_name"] = patient.name
        yield c
        db.session.remove()
        db.drop_all()


def _by_key(results):
    return {r["key"]: r for r in results}


def test_hba1c_does_not_grab_1_or_collide_with_hemoglobin():
    raw = (
        "Date: 2026-12-03\n"
        "Glycated Hemoglobin (HbA1c): 6.4 %   Reference: 4.0 - 5.6 %\n"
        "Mean Corpuscular Hemoglobin (MCH): 29.8 pg   27.0 - 33.0\n"
        "Hemoglobin (Hb): 13.8 g/dL   12.0 - 17.0\n"
    )
    res = _by_key(parse_biomarkers_from_text(raw))
    assert res["hba1c"]["measured_value"] == 6.4
    assert res["hba1c"]["status"] == "HIGH"
    assert res["mch"]["measured_value"] == 29.8
    assert res["mch"]["status"] == "NORMAL"
    assert res["hemoglobin"]["measured_value"] == 13.8
    assert res["hemoglobin"]["status"] == "NORMAL"


def test_indian_commas_and_platelet_unit_normalization():
    raw = (
        "Total Leukocyte Count (WBC): 7,800 /cumm   4,000 - 11,000\n"
        "Platelet Count: 2,40,000 /cumm   1,50,000 - 4,50,000\n"
    )
    res = _by_key(parse_biomarkers_from_text(raw))
    assert res["wbc"]["measured_value"] == 7800.0
    assert res["wbc"]["status"] == "NORMAL"
    assert res["platelets"]["measured_value"] == 2.4
    assert res["platelets"]["status"] == "NORMAL"

    low_plt = _by_key(parse_biomarkers_from_text("Platelets: 85,000 /cumm   1,50,000 - 4,50,000"))
    assert low_plt["platelets"]["measured_value"] == 0.85
    assert low_plt["platelets"]["status"] == "LOW"

    mach_plt = _by_key(parse_biomarkers_from_text("Platelet Count   240   x10^3/uL   150 - 450"))
    assert mach_plt["platelets"]["measured_value"] == 2.4
    assert mach_plt["platelets"]["status"] == "NORMAL"


def test_lipid_non_hdl_exclusions_and_inequality_ranges():
    raw = (
        "Total Cholesterol: 215 mg/dL   < 200 mg/dL\n"
        "Non-HDL Cholesterol: 177 mg/dL   < 130 mg/dL\n"
        "HDL Cholesterol: 38 mg/dL   > 40 mg/dL\n"
        "LDL Cholesterol: 132 mg/dL   < 100 mg/dL\n"
        "VLDL Cholesterol: 26 mg/dL   5 - 30 mg/dL\n"
    )
    res = _by_key(parse_biomarkers_from_text(raw))
    assert res["total_cholesterol"]["measured_value"] == 215.0
    assert res["total_cholesterol"]["status"] == "HIGH"
    assert res["hdl_cholesterol"]["measured_value"] == 38.0
    assert res["hdl_cholesterol"]["status"] == "LOW"
    assert res["ldl_cholesterol"]["measured_value"] == 132.0
    assert res["ldl_cholesterol"]["status"] == "HIGH"
    assert res["vldl_cholesterol"]["measured_value"] == 26.0
    assert res["vldl_cholesterol"]["status"] == "NORMAL"


def test_urea_bun_and_vitamins_extract_exact_values():
    raw = (
        "Blood Urea: 28 mg/dL\n"
        "Blood Urea Nitrogen (BUN): 13 mg/dL\n"
        "Vitamin B12: 245 pg/mL   200 - 900\n"
        "25-OH Vitamin D: 18.5 ng/mL   30 - 100\n"
        "Note: HbA1c 5.7-6.4 indicates prediabetes.\n"
    )
    res = _by_key(parse_biomarkers_from_text(raw))
    assert res["blood_urea"]["measured_value"] == 28.0
    assert res["blood_urea"]["status"] == "NORMAL"
    assert res["bun"]["measured_value"] == 13.0
    assert res["bun"]["status"] == "NORMAL"
    assert res["vitamin_b12"]["measured_value"] == 245.0
    assert res["vitamin_b12"]["status"] == "NORMAL"
    assert res["vitamin_d"]["measured_value"] == 18.5
    assert res["vitamin_d"]["status"] == "LOW"
    assert "hba1c" not in res  # Interpretation footnote skipped


def test_tabular_multicolumn_pdf_and_ocr_scale_guard_and_reanalyze(report_client):
    import pymupdf as fitz
    from PIL import Image, ImageDraw, ImageFont

    doc = fitz.open()
    page = doc.new_page()
    # Draw separate table columns at distinct x-coordinates on shared y-coordinates
    rows = [
        ("Test Name", "Result", "Unit", "Biological Ref"),
        ("Hemoglobin (Hb)", "11.2", "g/dL", "12.0 - 17.0"),
        ("Fasting Blood Sugar", "134", "mg/dL", "70 - 100"),
        ("HbA1c", "6.8", "%", "4.0 - 5.6"),
        ("Serum Creatinine", "0.95", "mg/dL", "0.6 - 1.2"),
    ]
    y = 80
    for name, val, unit, ref in rows:
        page.insert_text((50, y), name)
        page.insert_text((260, y), val)
        page.insert_text((340, y), unit)
        page.insert_text((430, y), ref)
        y += 22
    pdf_bytes = doc.tobytes()
    doc.close()

    res = report_client.post(
        "/api/reports/upload",
        data={
            "report_file": (io.BytesIO(pdf_bytes), "tabular_lab_report.pdf"),
            "report_title": "Tabular Lab Verification",
            "report_type": "Blood Test",
            "report_date": "2026-12-03",
            "laboratory_name": "Siliguri NABL Lab",
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 201
    rep = res.get_json()["report"]
    assert rep["total_tests_count"] == 4
    by_name = {r["test_name"]: r for r in rep["results"]}
    assert by_name["Hemoglobin (Hb)"]["measured_value"] == 11.2
    assert by_name["Hemoglobin (Hb)"]["status"] == "LOW"
    assert by_name["Fasting Blood Glucose (FBS)"]["measured_value"] == 134.0
    assert by_name["Fasting Blood Glucose (FBS)"]["status"] == "HIGH"
    assert by_name["HbA1c (Glycated Hemoglobin)"]["measured_value"] == 6.8
    assert by_name["HbA1c (Glycated Hemoglobin)"]["status"] == "HIGH"
    assert by_name["Serum Creatinine"]["measured_value"] == 0.95
    assert by_name["Serum Creatinine"]["status"] == "NORMAL"

    # Re-analyze endpoint works cleanly
    r_re = report_client.post(f"/api/reports/{rep['id']}/reanalyze")
    assert r_re.status_code == 200 and r_re.get_json()["success"] is True

    # Delete endpoint cleans up cleanly
    r_del = report_client.delete(f"/api/reports/{rep['id']}")
    assert r_del.status_code == 200 and r_del.get_json()["success"] is True

    # Also test PNG image report upload with OCR (realistic ~200-250 DPI lab printout)
    img = Image.new("RGB", (1200, 340), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 30)
    except Exception:
        font = None
    draw.text((30, 35), "Hemoglobin (Hb)   11.2 g/dL   12.0 - 17.0", fill="black", font=font)
    draw.text((30, 110), "HbA1c             6.5 %      4.0 - 5.6", fill="black", font=font)
    draw.text((30, 185), "Serum Creatinine  0.9 mg/dL  0.6 - 1.2", fill="black", font=font)
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    r_img = report_client.post(
        "/api/reports/upload",
        data={
            "report_file": (img_buf, "lab_scan.png"),
            "report_title": "Scanned Image Report",
            "report_type": "Blood Test",
            "report_date": "2026-12-03",
        },
        content_type="multipart/form-data",
    )
    assert r_img.status_code == 201
    img_rep = r_img.get_json()["report"]
    assert img_rep["total_tests_count"] >= 2
    img_by_name = {r["test_name"]: r for r in img_rep["results"]}
    if "Hemoglobin (Hb)" in img_by_name:
        assert img_by_name["Hemoglobin (Hb)"]["measured_value"] == 11.2
        assert img_by_name["Hemoglobin (Hb)"]["status"] == "LOW"
    if "HbA1c (Glycated Hemoglobin)" in img_by_name:
        assert img_by_name["HbA1c (Glycated Hemoglobin)"]["measured_value"] == 6.5
        assert img_by_name["HbA1c (Glycated Hemoglobin)"]["status"] == "HIGH"
    report_client.delete(f"/api/reports/{img_rep['id']}")
