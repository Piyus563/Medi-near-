"""
MediNear AI 5.0 — AI Medical Report Analyzer Service (services/report_analyzer_service.py)
Extracts, structures, analyzes, and explains medical laboratory test reports.
Technologies: PyMuPDF for text extraction, Tesseract OCR for scans, clinical regex parsing,
laboratory reference range evaluation, terminology simplification, and timeline tracking.
"""

import os
import re
import json
import logging
from datetime import datetime, date
from werkzeug.utils import secure_filename

# Configure PyMuPDF
try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        fitz = None

# Configure Tesseract OCR
try:
    import pytesseract
    from PIL import Image
    # Standard Windows install path check
    if os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    elif os.path.exists(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"
except ImportError:
    pytesseract = None
    Image = None

from models import (
    db, MedicalReport, MedicalReportResult, User, FamilyMember, get_utc_now
)

logger = logging.getLogger("medinear.reports")

ALLOWED_REPORT_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
MAX_REPORT_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

# -----------------------------------------------------------------------------
# Clinical Knowledge Base of Diagnostic Biomarkers & Reference Ranges
# -----------------------------------------------------------------------------
LAB_BIOMARKER_REGISTRY = {
    # 1. Hematology (Complete Blood Count - CBC)
    "hemoglobin": {
        "display_name": "Hemoglobin (Hb)",
        "category": "Hematology",
        "aliases": ["hemoglobin", "haemoglobin", "hb", "hgb"],
        "unit": "g/dL",
        "default_min": 12.0,
        "default_max": 17.0,
        "explanation": "Hemoglobin is the vital iron-rich protein in red blood cells that transports oxygen from your lungs to the rest of your body.",
        "low_hint": "Low levels may reflect anemia, iron deficiency, or chronic fatigue. Diet rich in leafy greens and iron may be advised.",
        "high_hint": "High levels may reflect dehydration, smoking, or elevated red cell mass."
    },
    "wbc": {
        "display_name": "White Blood Cell Count (WBC)",
        "category": "Hematology",
        "aliases": ["wbc", "total leukocyte count", "tlc", "white blood cells", "leukocyte count"],
        "unit": "/cumm",
        "default_min": 4000.0,
        "default_max": 11000.0,
        "explanation": "White blood cells form the cornerstone of your immune system, fighting off bacterial, viral, and inflammatory challenges.",
        "low_hint": "Lower counts can suggest viral exposure, immune suppression, or bone marrow suppression.",
        "high_hint": "Elevated counts typically occur in response to bacterial infection, bodily inflammation, or physical stress."
    },
    "platelets": {
        "display_name": "Platelet Count",
        "category": "Hematology",
        "aliases": ["platelet count", "platelets", "thrombocytes", "plt"],
        "unit": "Lakhs/cumm",
        "default_min": 1.5,
        "default_max": 4.5,
        "explanation": "Platelets are specialized cell fragments essential for forming blood clots and stopping bleeding after injury.",
        "low_hint": "Low platelets (thrombocytopenia) can cause easy bruising or bleeding; common in dengue or viral infections.",
        "high_hint": "Elevated platelets (thrombocytosis) can arise from reactive inflammation, tissue recovery, or iron deficiency."
    },
    "rbc": {
        "display_name": "Red Blood Cell Count (RBC)",
        "category": "Hematology",
        "aliases": ["rbc", "total rbc count", "erythrocyte count"],
        "unit": "million/uL",
        "default_min": 4.0,
        "default_max": 5.8,
        "explanation": "Red blood cells carry oxygen throughout tissues and transport carbon dioxide back to the lungs.",
        "low_hint": "Associated with anemia or nutritional deficiencies.",
        "high_hint": "Can occur with dehydration or living at high altitude."
    },
    "esr": {
        "display_name": "Erythrocyte Sedimentation Rate (ESR)",
        "category": "Hematology",
        "aliases": ["esr", "erythrocyte sedimentation rate"],
        "unit": "mm/hr",
        "default_min": 0.0,
        "default_max": 20.0,
        "explanation": "ESR is a general diagnostic marker that measures the rate at which red cells settle, indicating bodily inflammation.",
        "low_hint": "Normal physiological baseline.",
        "high_hint": "Elevated ESR indicates systemic inflammation, infection, or connective tissue responses."
    },

    # 2. Glycemic / Blood Sugar & Diabetes
    "fasting_blood_sugar": {
        "display_name": "Fasting Blood Glucose (FBS)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["fasting blood sugar", "fasting blood glucose", "fbs", "glucose fasting", "sugar fasting"],
        "unit": "mg/dL",
        "default_min": 70.0,
        "default_max": 100.0,
        "explanation": "Fasting blood sugar measures plasma glucose after an overnight fast of at least 8 to 10 hours.",
        "low_hint": "Hypoglycemia (under 70 mg/dL) can trigger shakiness, sweating, or dizziness.",
        "high_hint": "Values between 100-125 mg/dL suggest prediabetes; 126 mg/dL or higher on repeat tests indicates diabetes."
    },
    "ppbs": {
        "display_name": "Post Prandial Blood Glucose (PPBS)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["post prandial blood sugar", "post prandial glucose", "ppbs", "glucose post prandial", "sugar pp"],
        "unit": "mg/dL",
        "default_min": 70.0,
        "default_max": 140.0,
        "explanation": "PPBS measures your blood glucose exactly 2 hours after a meal, evaluating how efficiently your body clears dietary carbohydrates.",
        "low_hint": "Rarely observed; may indicate excessive insulin or reactive hypoglycemia.",
        "high_hint": "Values above 140 mg/dL indicate impaired glucose tolerance or diabetic response."
    },
    "hba1c": {
        "display_name": "HbA1c (Glycated Hemoglobin)",
        "category": "Biochemistry & Diabetes",
        "aliases": ["hba1c", "glycated hemoglobin", "glycosylated hemoglobin", "a1c"],
        "unit": "%",
        "default_min": 4.0,
        "default_max": 5.6,
        "explanation": "HbA1c provides a reliable 3-month average of your blood sugar levels by measuring sugar bound to red blood cell hemoglobin.",
        "low_hint": "Generally optimal glycemic baseline.",
        "high_hint": "5.7% to 6.4% indicates prediabetes; 6.5% or higher reflects diabetes mellitus requiring clinical attention."
    },

    # 3. Lipid Profile & Heart Health
    "total_cholesterol": {
        "display_name": "Total Cholesterol",
        "category": "Lipid Profile",
        "aliases": ["total cholesterol", "serum cholesterol", "cholesterol total"],
        "unit": "mg/dL",
        "default_min": 125.0,
        "default_max": 200.0,
        "explanation": "Total cholesterol quantifies all cholesterol circulating in your bloodstream, including beneficial and atherogenic fractions.",
        "low_hint": "Very low values are uncommon, occasionally seen in severe malnutrition or hyperthyroidism.",
        "high_hint": "Values above 200 mg/dL can accelerate arterial plaque accumulation; diet and cardio fitness are recommended."
    },
    "triglycerides": {
        "display_name": "Serum Triglycerides",
        "category": "Lipid Profile",
        "aliases": ["triglycerides", "serum triglycerides", "tg"],
        "unit": "mg/dL",
        "default_min": 50.0,
        "default_max": 150.0,
        "explanation": "Triglycerides are the primary form of fat stored in your body, derived from surplus dietary calories, sugars, and carbohydrates.",
        "low_hint": "Healthy low cardiovascular baseline.",
        "high_hint": "Elevated triglycerides are linked to metabolic syndrome, high carb intake, or fatty liver."
    },
    "hdl_cholesterol": {
        "display_name": "HDL Cholesterol (Good)",
        "category": "Lipid Profile",
        "aliases": ["hdl cholesterol", "hdl", "high density lipoprotein"],
        "unit": "mg/dL",
        "default_min": 40.0,
        "default_max": 65.0,
        "explanation": "High-Density Lipoprotein (HDL) acts as vascular scavengers, carrying excess cholesterol from arteries back to the liver for excretion.",
        "low_hint": "Low HDL (under 40 mg/dL) increases cardiovascular risk. Regular aerobic exercise helps raise it.",
        "high_hint": "Higher levels (>50-60 mg/dL) provide cardiovascular protection."
    },
    "ldl_cholesterol": {
        "display_name": "LDL Cholesterol (Bad)",
        "category": "Lipid Profile",
        "aliases": ["ldl cholesterol", "ldl", "low density lipoprotein", "calculated ldl"],
        "unit": "mg/dL",
        "default_min": 50.0,
        "default_max": 100.0,
        "explanation": "Low-Density Lipoprotein (LDL) deposits excess cholesterol inside blood vessel walls, potentially leading to arterial narrowing.",
        "low_hint": "Favorable cardiovascular baseline.",
        "high_hint": "Values over 100-130 mg/dL warrant clinical review, reduced saturated fats, and lifestyle modifications."
    },

    # 4. Renal Function (Kidneys / KFT / RFT)
    "creatinine": {
        "display_name": "Serum Creatinine",
        "category": "Renal Function",
        "aliases": ["serum creatinine", "creatinine", "s. creatinine", "sr creatinine"],
        "unit": "mg/dL",
        "default_min": 0.6,
        "default_max": 1.2,
        "explanation": "Creatinine is a waste byproduct of muscle breakdown cleanly filtered by healthy kidneys into the urine.",
        "low_hint": "May occur in low muscle mass, advanced age, or low dietary protein.",
        "high_hint": "Elevated creatinine points to reduced kidney filtration; require hydration check and nephrological review."
    },
    "blood_urea": {
        "display_name": "Blood Urea Nitrogen (BUN)",
        "category": "Renal Function",
        "aliases": ["blood urea nitrogen", "bun", "blood urea", "urea"],
        "unit": "mg/dL",
        "default_min": 7.0,
        "default_max": 20.0,
        "explanation": "Urea is formed in the liver from protein metabolism and eliminated through renal filtration.",
        "low_hint": "Can reflect low-protein diet or high fluid intake.",
        "high_hint": "Elevations suggest dehydration, high-protein intake, or impaired renal excretion."
    },
    "uric_acid": {
        "display_name": "Serum Uric Acid",
        "category": "Renal Function",
        "aliases": ["uric acid", "serum uric acid", "s. uric acid"],
        "unit": "mg/dL",
        "default_min": 3.5,
        "default_max": 7.2,
        "explanation": "Uric acid is generated from purine breakdown in foods (red meat, seafood, legumes) and excreted through kidneys.",
        "low_hint": "Uncommon, rarely of clinical concern.",
        "high_hint": "High uric acid can form urate crystals leading to joint pain (gout) or kidney stones."
    },

    # 5. Liver Function (LFT)
    "sgot_ast": {
        "display_name": "SGOT / AST (Aspartate Aminotransferase)",
        "category": "Liver Function",
        "aliases": ["sgot", "ast", "aspartate aminotransferase", "aspartate transaminase"],
        "unit": "U/L",
        "default_min": 10.0,
        "default_max": 40.0,
        "explanation": "SGOT is an enzyme found in liver cells, heart, and muscle tissue that spills into blood during tissue stress.",
        "low_hint": "Standard physiological baseline.",
        "high_hint": "Elevations can reflect liver inflammation, fatty liver, alcohol stress, or muscular exertion."
    },
    "sgpt_alt": {
        "display_name": "SGPT / ALT (Alanine Aminotransferase)",
        "category": "Liver Function",
        "aliases": ["sgpt", "alt", "alanine aminotransferase", "alanine transaminase"],
        "unit": "U/L",
        "default_min": 10.0,
        "default_max": 45.0,
        "explanation": "SGPT is concentrated primarily within liver cells and is a sensitive indicator of liver injury or inflammation.",
        "low_hint": "Healthy liver function.",
        "high_hint": "Elevated SGPT indicates hepatic inflammation, medication impact, or metabolic fatty liver."
    },
    "total_bilirubin": {
        "display_name": "Total Bilirubin",
        "category": "Liver Function",
        "aliases": ["total bilirubin", "serum bilirubin", "bilirubin total"],
        "unit": "mg/dL",
        "default_min": 0.2,
        "default_max": 1.2,
        "explanation": "Bilirubin is a yellowish bile pigment formed from natural breakdown of old red blood cells processed by the liver.",
        "low_hint": "Normal clinical baseline.",
        "high_hint": "Elevated bilirubin causes jaundice (yellowing of eyes and skin); requires prompt liver/gallbladder evaluation."
    },

    # 6. Thyroid Function
    "tsh": {
        "display_name": "Thyroid Stimulating Hormone (TSH)",
        "category": "Thyroid Profile",
        "aliases": ["tsh", "thyroid stimulating hormone", "ultrasensitive tsh"],
        "unit": "uIU/mL",
        "default_min": 0.4,
        "default_max": 4.5,
        "explanation": "TSH is produced by the pituitary gland to command your thyroid gland how much hormone (T3/T4) to produce.",
        "low_hint": "Suppressed TSH often indicates hyperthyroidism (overactive thyroid).",
        "high_hint": "Elevated TSH signals hypothyroidism (underactive thyroid), commonly causing lethargy, cold intolerance, or weight gain."
    }
}

# -----------------------------------------------------------------------------
# 1. Text Extraction: PyMuPDF for PDFs & Tesseract OCR for Scanned Images
# -----------------------------------------------------------------------------
def extract_text_from_file(file_path: str, file_ext: str) -> tuple[str, str]:
    """
    Extracts text from PDF or image using PyMuPDF and Tesseract OCR.
    Returns: (extracted_text, ocr_engine_used)
    """
    extracted_text = ""
    engine_used = "None"
    ext = file_ext.lower().replace(".", "")

    if ext == "pdf":
        if fitz:
            try:
                doc = fitz.open(file_path)
                pdf_texts = []
                for page_num in range(len(doc)):
                    page = doc[page_num]
                    page_text = page.get_text("text")
                    if page_text and len(page_text.strip()) > 30:
                        pdf_texts.append(page_text)
                    elif pytesseract and Image:
                        # Scanned PDF page fallback: render page to pixmap and run OCR
                        pix = page.get_pixmap(dpi=150)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        ocr_page = pytesseract.image_to_string(img)
                        if ocr_page:
                            pdf_texts.append(ocr_page)
                            engine_used = "PyMuPDF+TesseractOCR"
                doc.close()
                extracted_text = "\n".join(pdf_texts).strip()
                if engine_used == "None":
                    engine_used = "PyMuPDF"
            except Exception as e:
                logger.warning("PyMuPDF PDF extraction failed: %s", e)
                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        fallback_txt = f.read()
                    if any(term in fallback_txt for term in ["Hemoglobin", "Glucose", "Platelet", "Blood", "Count"]):
                        extracted_text = fallback_txt.strip()
                        engine_used = "PlainTextFallback"
                except Exception:
                    pass

    elif ext in ["png", "jpg", "jpeg"]:
        if pytesseract and Image:
            try:
                img = Image.open(file_path)
                extracted_text = pytesseract.image_to_string(img)
                engine_used = "TesseractOCR"
            except Exception as e:
                logger.warning("Tesseract image OCR failed: %s", e)

    return extracted_text.strip(), engine_used

# -----------------------------------------------------------------------------
# 2. Clinical Regex Parser & Biomarker Extractor
# -----------------------------------------------------------------------------
def parse_biomarkers_from_text(raw_text: str) -> list[dict]:
    """
    Scans extracted lab report text to identify biomarker names, numeric values,
    units, and lab reference ranges.
    """
    if not raw_text:
        return []

    results = []
    lines = raw_text.splitlines()

    for biomarker_key, meta in LAB_BIOMARKER_REGISTRY.items():
        found = False
        for line in lines:
            line_clean = line.strip()
            if not line_clean or len(line_clean) < 4:
                continue

            # Check if any alias exists in line
            line_lower = line_clean.lower()
            matched_alias = None
            for alias in meta["aliases"]:
                # Word boundary check for short aliases
                pattern = r'\b' + re.escape(alias) + r'\b' if len(alias) <= 4 else re.escape(alias)
                if re.search(pattern, line_lower):
                    matched_alias = alias
                    break

            if matched_alias:
                # Extract numeric values in this line
                numbers = re.findall(r'(\d+(?:\.\d+)?)', line_clean)
                if numbers:
                    val_float = float(numbers[0])
                    # Handle platelet count scaled in 100,000s vs Lakhs
                    if biomarker_key == "platelets" and val_float > 1000:
                        val_float = round(val_float / 100000.0, 2)
                    elif biomarker_key == "wbc" and val_float < 50:
                        val_float = round(val_float * 1000.0, 0)

                    # Determine reference range
                    ref_min = meta["default_min"]
                    ref_max = meta["default_max"]

                    # Check if lab specified its own range in line (e.g. "12.0 - 15.5")
                    range_match = re.search(r'(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)', line_clean)
                    if range_match and len(numbers) >= 3:
                        try:
                            # Usually value is first, range is second and third
                            r_min = float(range_match.group(1))
                            r_max = float(range_match.group(2))
                            if r_min < r_max:
                                ref_min, ref_max = r_min, r_max
                        except Exception:
                            pass

                    # Determine status
                    status = "NORMAL"
                    if val_float < ref_min:
                        status = "LOW"
                    elif val_float > ref_max:
                        status = "HIGH"

                    results.append({
                        "key": biomarker_key,
                        "test_name": meta["display_name"],
                        "test_category": meta["category"],
                        "measured_value": val_float,
                        "value_text": str(val_float),
                        "unit": meta["unit"],
                        "reference_min": ref_min,
                        "reference_max": ref_max,
                        "reference_text": f"{ref_min} - {ref_max} {meta['unit']}",
                        "status": status,
                        "terminology_explanation": meta["explanation"],
                        "clinical_note": meta["low_hint"] if status == "LOW" else (meta["high_hint"] if status == "HIGH" else "Within standard reference limits.")
                    })
                    found = True
                    break

    return results

# -----------------------------------------------------------------------------
# 3. Report Interpretation & Patient-Friendly Summary Generator
# -----------------------------------------------------------------------------
def generate_report_summary(results: list[dict], patient_name: str = "Patient") -> tuple[str, str]:
    """
    Synthesizes an intelligent, safe, patient-understandable explanation of the report.
    Returns: (ai_summary, ai_interpretation)
    """
    if not results:
        return (
            "Medical report successfully archived. No automated blood test markers were detected in standard tabular format.",
            "Please review the uploaded report document directly with your treating physician for personalized interpretation."
        )

    total_count = len(results)
    abnormal_items = [r for r in results if r["status"] in ["HIGH", "LOW", "CRITICAL"]]
    abnormal_count = len(abnormal_items)

    # 1. Summary
    if abnormal_count == 0:
        summary = (
            f"All {total_count} evaluated laboratory parameters are within their standard physiological reference ranges. "
            f"Glycemic, hematological, and organ filtration markers indicate baseline health stability."
        )
    else:
        ab_names = [f"{a['test_name']} ({a['status']} at {a['value_text']} {a['unit']})" for a in abnormal_items]
        summary = (
            f"Analysis of {total_count} diagnostic parameters identified {abnormal_count} value(s) outside "
            f"standard clinical reference ranges: {', '.join(ab_names)}."
        )

    # 2. Detailed Interpretation
    interpretation_lines = [
        f"**Health Summary for {patient_name}:**",
    ]

    if abnormal_items:
        interpretation_lines.append("\n**Findings Outside Reference Limits:**")
        for item in abnormal_items:
            interpretation_lines.append(
                f"- **{item['test_name']}**: Measured at **{item['value_text']} {item['unit']}** "
                f"(Reference range: {item['reference_text']}). Status: **{item['status']}**.\n"
                f"  *Clinical Context:* {item['clinical_note']}"
            )
        interpretation_lines.append(
            "\n**Important Notice:** Out-of-range laboratory values do NOT constitute a definitive disease diagnosis. "
            "Normal variations can arise from hydration, recent diet, stress, or laboratory calibration. "
            "Please present this analysis to your doctor for clinical correlation."
        )
    else:
        interpretation_lines.append(
            "\nYour diagnostic markers demonstrate healthy biological function across the panels reviewed. "
            "Continue standard nutritional habits, adequate hydration, and schedule routine preventive checkups."
        )

    interpretation = "\n".join(interpretation_lines)
    return summary, interpretation

# -----------------------------------------------------------------------------
# 4. Save and Process Uploaded Report
# -----------------------------------------------------------------------------
def process_report_upload(
    user_id: int,
    file_storage,
    report_title: str,
    report_type: str = "Blood Test",
    report_date_str: str = None,
    laboratory_name: str = "Diagnostic Laboratory",
    family_member_id: int = None
) -> tuple[dict, int]:
    """
    Validates, saves, extracts, and analyzes an uploaded medical report.
    Returns: (response_data_dict, http_status_code)
    """
    if not file_storage or not file_storage.filename:
        return {"success": False, "message": "No file uploaded."}, 400

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        return {"success": False, "message": "File format not supported. Please upload a PDF, PNG, or JPG file."}, 400

    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_REPORT_EXTENSIONS:
        return {
            "success": False,
            "message": f"Invalid file type '.{ext}'. Allowed formats: PDF, PNG, JPG, JPEG."
        }, 400

    # Ensure private uploads folder outside static exists
    upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "instance", "uploads", "medical_reports")
    os.makedirs(upload_dir, exist_ok=True)

    # Unique secure storage filename
    unique_filename = f"med_report_{user_id}_{int(datetime.now().timestamp())}_{filename}"
    save_path = os.path.join(upload_dir, unique_filename)
    file_storage.save(save_path)
    file_size = os.path.getsize(save_path)

    if file_size > MAX_REPORT_SIZE_BYTES:
        try:
            os.remove(save_path)
        except Exception:
            pass
        return {"success": False, "message": "File exceeds the 10MB upload size limit."}, 400

    # Parse report date
    rep_date = None
    if report_date_str:
        try:
            rep_date = datetime.strptime(report_date_str, "%Y-%m-%d").date()
        except ValueError:
            rep_date = date.today()
    else:
        rep_date = date.today()

    # Step 1: Text extraction
    extracted_text, ocr_engine = extract_text_from_file(save_path, ext)

    # Step 2: Biomarker extraction
    biomarkers = parse_biomarkers_from_text(extracted_text)

    # Target patient name for explanation
    user = db.session.get(User, user_id)
    pat_name = user.name if user else "Patient"
    if family_member_id:
        fam = FamilyMember.query.filter_by(id=family_member_id, primary_user_id=user_id).first()
        if fam:
            pat_name = fam.name

    # Step 3: Synthesis of summary & explanation
    summary, interpretation = generate_report_summary(biomarkers, pat_name)
    abnormal_count = sum(1 for b in biomarkers if b["status"] in ["HIGH", "LOW", "CRITICAL"])

    # Step 4: Persist MedicalReport in DB
    report_rec = MedicalReport(
        user_id=user_id,
        family_member_id=family_member_id,
        report_title=report_title or f"{report_type} Report",
        report_type=report_type or "Blood Test",
        report_date=rep_date,
        laboratory_name=laboratory_name or "Diagnostic Laboratory",
        file_path=save_path,
        file_name=filename,
        file_type=ext,
        file_size_bytes=file_size,
        extracted_text=extracted_text[:4000] if extracted_text else "",
        ai_summary=summary,
        ai_interpretation=interpretation,
        abnormal_count=abnormal_count,
        total_tests_count=len(biomarkers),
        ocr_engine_used=ocr_engine,
        status="PROCESSED"
    )
    db.session.add(report_rec)
    db.session.commit()

    # Step 5: Persist results
    for b in biomarkers:
        res_rec = MedicalReportResult(
            report_id=report_rec.id,
            test_name=b["test_name"],
            test_category=b["test_category"],
            measured_value=b["measured_value"],
            value_text=b["value_text"],
            unit=b["unit"],
            reference_min=b["reference_min"],
            reference_max=b["reference_max"],
            reference_text=b["reference_text"],
            status=b["status"],
            terminology_explanation=b["terminology_explanation"],
            clinical_note=b["clinical_note"]
        )
        db.session.add(res_rec)
    db.session.commit()

    return {
        "success": True,
        "message": "Medical report uploaded and analyzed successfully.",
        "report": report_rec.to_dict()
    }, 201

# -----------------------------------------------------------------------------
# 5. Historical Biomarker Comparison Over Time
# -----------------------------------------------------------------------------
def get_historical_biomarker_trends(user_id: int, test_name: str = None, family_member_id: int = None) -> list[dict]:
    """
    Returns time-series data points for a specific test marker (e.g. Hemoglobin, Fasting Blood Glucose)
    across all uploaded reports for trend charting in Chart.js.
    """
    query = db.session.query(
        MedicalReport.report_date,
        MedicalReport.report_title,
        MedicalReportResult.test_name,
        MedicalReportResult.measured_value,
        MedicalReportResult.value_text,
        MedicalReportResult.unit,
        MedicalReportResult.reference_min,
        MedicalReportResult.reference_max,
        MedicalReportResult.status
    ).join(MedicalReport, MedicalReportResult.report_id == MedicalReport.id).filter(
        MedicalReport.user_id == user_id
    )

    if family_member_id:
        query = query.filter(MedicalReport.family_member_id == family_member_id)
    else:
        query = query.filter(MedicalReport.family_member_id == None)

    if test_name:
        query = query.filter(MedicalReportResult.test_name.ilike(f"%{test_name}%"))

    records = query.order_by(MedicalReport.report_date.asc()).all()

    trends = []
    for r in records:
        trends.append({
            "date": r.report_date.isoformat() if r.report_date else "Unknown",
            "report_title": r.report_title,
            "test_name": r.test_name,
            "measured_value": r.measured_value,
            "value_text": r.value_text,
            "unit": r.unit,
            "ref_min": r.reference_min,
            "ref_max": r.reference_max,
            "status": r.status
        })

    return trends
