"""
MediNear AI — Intelligent Healthcare Specialty Triage Engine (ai_triage.py)
Supports English, Hinglish, Hindi, and Bengali medical symptom queries for Siliguri region.
Connects directly to SQLite Doctor provider database.
"""

import re
import math
from models import Doctor, calculate_haversine_distance, SILIGURI_DEFAULT_COORDS

# -----------------------------------------------------------------------------
# 1. Emergency Red-Flag Lexicon (Acute symptoms requiring emergency response)
# -----------------------------------------------------------------------------
EMERGENCY_TRIGGERS = [
    # English
    "chest pain", "heart attack", "shortness of breath", "severe breathing",
    "difficulty breathing", "unconscious", "stroke", "paralysis", "heavy bleeding",
    "profuse bleeding", "seizure", "convulsion", "electric shock", "poison",
    "head trauma", "severe burn", "choking",
    # Hinglish & Hindi (Latin & Devanagari)
    "seene me dard", "seene mein dard", "chhati me dard", "dil ka daura",
    "saas lene me taklif", "saans me takleef", "behosh", "daura padna", "khoon behna",
    "lakwa", "seene me jalan", "छाती", "सांस", "बेहोश", "दौरा", "सीने में दर्द",
    # Bengali (Latin & Bengali script)
    "buker byatha", "buke byatha", "shwashkosto", "behosh", "rokto pora",
    "বুকে ব্যথা", "শ্বাসকষ্ট", "অজ্ঞান", "রক্তপাত"
]

# -----------------------------------------------------------------------------
# 2. Clinical Specialty Knowledge Base & Multilingual Trigger Keywords
# -----------------------------------------------------------------------------
SPECIALTY_KNOWLEDGE_BASE = {
    "Dermatologist": {
        "display_name": "Dermatologist",
        "db_keyword": "Dermatologist",
        "description": "Skin, hair, nail, and allergy clinical diagnostics.",
        "reasons": {
            "en": "Specialized in skin allergies, rashes, acne, fungal infections, and dermatological care.",
            "hi": "त्वचा, मुंहासे, एलर्जी, खुजली और बालों की समस्याओं के लिए त्वचा विशेषज्ञ (Dermatologist) उपयुक्त हैं।",
            "bn": "ত্বকের এলার্জি, ফুসকুড়ি, চুলকানি এবং ত্বকের যত্নের জন্য চর্মরোগ বিশেষজ্ঞ (Dermatologist) উপযুক্ত।"
        },
        "keywords": [
            # English
            "skin", "rash", "acne", "hair", "hair fall", "itching", "eczema",
            "allergy", "scalp", "dermatologist", "dermatology", "pimples",
            "psoriasis", "fungal", "ringworm", "hives", "pigmentation", "boil",
            # Hinglish / Hindi
            "skin specialist", "chamdi", "twacha", "khujli", "muhase", "muhaase",
            "baal jhadna", "dandruff", "daag", "dhabbe", "chaale", "dad", "khaaj",
            "त्वचा", "खुजली", "मुंहासे", "बाल झड़ना", "दाद",
            # Bengali
            "twak", "chulkani", "chul pora", "allergy", "ghamachi", "khorosh",
            "ত্বক", "চুলকানি", "চুল পড়া", "ব্রণ", "দাদ"
        ]
    },
    "Dentist": {
        "display_name": "Dentist",
        "db_keyword": "Dentist",
        "description": "Oral health, teeth restoration, gum treatment, and extractions.",
        "reasons": {
            "en": "Specialized in toothache relief, cavities, root canal treatment, and gum care.",
            "hi": "दांत के दर्द, मसूड़ों की सूजन, कैविटी और ओरल केयर के लिए दंत चिकित्सक (Dentist) उपयुक्त हैं।",
            "bn": "দাঁতের ব্যথা, মাড়ির সমস্যা এবং দাঁত তোলার জন্য ডেন্টিস্ট (Dentist) পরামর্শযোগ্য।"
        },
        "keywords": [
            # English
            "dentist", "dental", "tooth", "teeth", "gum", "cavity", "toothache",
            "wisdom tooth", "bleeding gum", "root canal", "scaling", "braces",
            "molar", "denture", "sensitive teeth",
            # Hinglish / Hindi
            "daant", "daanth", "dant", "daant me dard", "daant dard", "masooda",
            "masudo se khoon", "daant nikalna", "dant chikitsak", "keeda",
            "दांत", "दांत दर्द", "मसूड़े", "मसूड़ों से खून", "दंत",
            # Bengali
            "dant", "danto", "dante byatha", "mari", "dant tola",
            "দাঁত", "দাঁতের ব্যথা", "মাড়ি", "দাঁত তোলা"
        ]
    },
    "Eye Specialist": {
        "display_name": "Eye Specialist (Ophthalmologist)",
        "db_keyword": "Eye Specialist",
        "description": "Vision refraction, cornea, retina, cataract, and optical health.",
        "reasons": {
            "en": "Specialized in refractive errors, vision impairment, cataract screening, and eye strain.",
            "hi": "आंखों के दर्द, कम दिखने, चश्मे के नंबर, मोतियाबिंद और दृष्टि जांच के लिए नेत्र रोग विशेषज्ञ (Eye Specialist) उपयुक्त हैं।",
            "bn": "চোখের সমস্যা, ঝাপসা দৃষ্টি, ছানি এবং চোখের পাওয়ার পরীক্ষার জন্য চক্ষু বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "eye", "ophthalmologist", "optometrist", "vision", "blur", "cornea",
            "glasses", "spectacles", "cataract", "glaucoma", "dry eye", "red eye",
            "squint", "eye strain", "retina", "lasik", "conjunctivitis", "floaters",
            # Hinglish / Hindi
            "aankh", "aankhon", "aankhon ke doctor", "aankh me dard", "kam dikhna",
            "dhundhla", "chashma", "motiyabind", "aankh lal", "netra rog",
            "आंख", "आंखें", "नेत्र", "दृष्टि", "चश्मा", "मोतियाबिंद", "धुंधला",
            # Bengali
            "chokh", "chokher doctor", "chokhe byatha", "jhopsa", "chani",
            "চোখ", "চোখের ডাক্তার", "ঝাপসা দৃষ্টি", "ছানি"
        ]
    },
    "Pediatrician": {
        "display_name": "Pediatrician (Child Specialist)",
        "db_keyword": "Pediatrician",
        "description": "Infant care, child growth monitoring, vaccinations, and pediatric medicine.",
        "reasons": {
            "en": "Specialized in infant health, pediatric immunization, childhood illnesses, and growth milestones.",
            "hi": "नवजात शिशुओं और बच्चों के बुखार, टीकाकरण, विकास और स्वास्थ्य देखभाल के लिए शिशु रोग विशेषज्ञ (Pediatrician) उपयुक्त हैं।",
            "bn": "নবজাতক ও শিশুদের স্বাস্থ্য, টিকা, জ্বর এবং শিশু রোগের জন্য শিশু বিশেষজ্ঞ (Pediatrician) উপযুক্ত।"
        },
        "keywords": [
            # English
            "pediatrician", "child", "baby", "infant", "toddler", "vaccination",
            "immunization", "newborn", "growth", "child doctor", "pediatric",
            "kids health", "pediatrics",
            # Hinglish / Hindi
            "bachcha", "bachche", "bachhe", "bacche", "bache", "shishu", "shishu rog",
            "chota bachha", "bachche ke liye doctor", "bacchon ke doctor", "teeka",
            "बच्चा", "बच्चे", "शिशु", "बाल रोग", "टीकाकरण",
            # Bengali
            "bachha", "shishu", "chotoder doctor", "tika", "shishu rog",
            "শিশু", "বাচ্চা", "শিশুরোগ", "টিকা"
        ]
    },
    "Orthopedic": {
        "display_name": "Orthopedic Surgeon",
        "db_keyword": "Orthopedic",
        "description": "Bone fractures, joints, spine, arthritis, knee replacement, and sports trauma.",
        "reasons": {
            "en": "Specialized in musculoskeletal disorders, joint pain, spine care, fractures, and arthritis.",
            "hi": "हड्डी के फ्रैक्चर, जोड़ों के दर्द, घुटनों की समस्या, गठिया और रीढ़ की हड्डी के लिए आर्थोपेडिक विशेषज्ञ उपयुक्त हैं।",
            "bn": "হাড়ের ফ্র্যাকচার, জয়েন্টে ব্যথা, হাঁটু ও কোমরের সমস্যার জন্য অর্থোপেডিক বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "orthopedic", "ortho", "bone", "joint", "fracture", "knee", "spine",
            "arthritis", "back pain", "cervical", "ligament", "hip", "osteoporosis",
            "sciatica", "spondylitis", "slip disc", "shoulder pain", "ankle sprain",
            # Hinglish / Hindi
            "haddi", "haddi ke doctor", "jod me dard", "ghutna", "kamar dard",
            "moch", "fracture ho gaya", "reerh ki haddi", "gathiya", "bone doctor",
            "हड्डी", "जोड़", "घुटना", "कमर दर्द", "गठिया", "मोच",
            # Bengali
            "har", "hantu", "komor byatha", "fracture", "gath", "harer doctor",
            "হাড়", "হাঁটু", "কোমর ব্যথা", "হাড়ের ডাক্তার", "বাত"
        ]
    },
    "ENT Specialist": {
        "display_name": "ENT Specialist",
        "db_keyword": "ENT",
        "description": "Ear infections, hearing diagnostics, sinus endoscopies, and throat disorders.",
        "reasons": {
            "en": "Specialized in ear pain, sinus headaches, throat infections, tonsillitis, and nasal allergies.",
            "hi": "कान में दर्द, कान बहना, साइनस, गले की खराश, टॉन्सिल और नाक की एलर्जी के लिए कान-नाक-गला (ENT) विशेषज्ञ उपयुक्त हैं।",
            "bn": "কান, নাক ও গলার সমস্যা, সাইনাস, টনসিল এবং শ্রবণ সমস্যার জন্য ইএনটি (ENT) বিশেষজ্ঞ উপযুক্ত।"
        },
        "keywords": [
            # English
            "ent", "ear", "nose", "throat", "sinus", "tonsil", "hearing", "tinnitus",
            "ear pain", "ear discharge", "voice", "hoarseness", "adenoid", "snoring",
            "nasal polyps", "earache", "throat infection",
            # Hinglish / Hindi
            "kaan", "naak", "gala", "kaan me dard", "kaan behna", "gale me kharash",
            "tonsils", "sinus dard", "awaz baithna", "ent doctor", "kan nak gala",
            "कान", "नाक", "गला", "टॉन्सिल", "साइनस",
            # Bengali
            "kan", "nak", "gala", "kane byatha", "galay kharakh", "tonshil",
            "কান", "নাক", "গলা", "কান ব্যথা"
        ]
    },
    "Gynecologist": {
        "display_name": "Gynecologist & Obstetrician",
        "db_keyword": "Gynecologist",
        "description": "Maternal healthcare, prenatal monitoring, PCOD/PCOS, and women's health.",
        "reasons": {
            "en": "Specialized in prenatal care, pregnancy monitoring, menstrual irregularities, and female wellness.",
            "hi": "गर्भावस्था, प्रसवपूर्व देखभाल, मासिक धर्म की अनियमितता, पीसीओडी और महिला स्वास्थ्य के लिए स्त्री रोग विशेषज्ञ (Gynecologist) उपयुक्त हैं।",
            "bn": "গর্ভাবস্থা, প্রসবপূর্ব সেবা, অনিয়মিত পিরিয়ড এবং নারী স্বাস্থ্যের জন্য স্ত্রীরোগ বিশেষজ্ঞ (Gynecologist) উপযুক্ত।"
        },
        "keywords": [
            # English
            "gynecologist", "gyno", "gynaecologist", "pregnancy", "pregnant", "period",
            "menstrual", "maternity", "pcod", "pcos", "ovary", "uterus", "cramps",
            "prenatal", "postnatal", "infertility", "fibroid", "women doctor",
            # Hinglish / Hindi
            "mahila doctor", "garbh", "garbhwati", "periods", "mahina aana",
            "pet ke niche dard", "pregnancy checkup", "stree rog",
            "गर्भवती", "मासिक धर्म", "स्त्री रोग", "महिला डॉक्टर", "गर्भ",
            # Bengali
            "gorbhoboti", "period", "mashik", "stri rog", "nari swasthya",
            "গর্ভবতী", "মাসিক", "স্ত্রীরোগ", "মহিলা ডাক্তার"
        ]
    },
    "Cardiologist": {
        "display_name": "Cardiologist",
        "db_keyword": "Cardiologist",
        "description": "Cardiovascular diagnosis, hypertension, ECG, echocardiography, and heart care.",
        "reasons": {
            "en": "Specialized in high blood pressure, palpitations, cholesterol management, and cardiac health.",
            "hi": "उच्च रक्तचाप (High BP), दिल की धड़कन तेज होना, कोलेस्ट्रॉल और हृदय संबंधी स्वास्थ्य के लिए कार्डियोलॉजिस्ट उपयुक्त हैं।",
            "bn": "উচ্চ রক্তচাপ, বুক ধড়ফড় করা, কোলেস্টেরল এবং হৃদরোগ সংক্রান্ত যত্নের জন্য কার্ডিওলজিস্ট উপযুক্ত।"
        },
        "keywords": [
            # English
            "cardiologist", "cardiac", "cardio", "blood pressure", "high bp", "hypertension",
            "palpitation", "cholesterol", "heart rate", "ecg", "echo", "angioplasty",
            "arrhythmia", "heart doctor",
            # Hinglish / Hindi
            "dil ke doctor", "dil ki bimari", "bp badhna", "blood pressure badhna",
            "dil tez dhadakna", "hriday rog",
            "दिल", "हृदय", "रक्तचाप", "बीपी", "धड़कन",
            # Bengali
            "hridrog", "high bp", "buk dhorfor", "cholersterol",
            "হৃদরোগ", "উচ্চ রক্তচাপ", "বুক ধড়ফড়"
        ]
    },
    "General Physician": {
        "display_name": "General Physician",
        "db_keyword": "General Physician",
        "description": "Comprehensive primary care, internal medicine, fever, diabetes, and infections.",
        "reasons": {
            "en": "Specialized in primary internal medicine, viral fevers, seasonal infections, and overall health checkups.",
            "hi": "वायरल बुखार, सर्दी-खांसी, कमजोरी, सिरदर्द, मधुमेह (शुगर) और सामान्य स्वास्थ्य जांच के लिए जनरल फिजिशियन उपयुक्त हैं।",
            "bn": "সাধারণ জ্বর, সর্দি, কাশি, মাথাব্যথা, দুর্বলতা এবং সামগ্রিক স্বাস্থ্য পরীক্ষার জন্য জেনারেল ফিজিশিয়ান উপযুক্ত।"
        },
        "keywords": [
            # English
            "general physician", "physician", "doctor", "fever", "cold", "cough",
            "flu", "headache", "weakness", "body ache", "fatigue", "vomiting",
            "nausea", "diarrhea", "indigestion", "acidity", "diabetes", "sugar",
            "infection", "routine checkup", "primary care", "malaise", "dizziness",
            # Hinglish / Hindi
            "bukhar", "khasi", "zukam", "sardi", "sir dard", "sar dard", "kamzori",
            "thakan", "chakkar", "pet kharab", "gas", "sugar ki bimari",
            "samanya rog", "dawa chahiye",
            "बुखार", "खांसी", "जुकाम", "सर्दी", "सिरदर्द", "कमजोरी", "थकान",
            # Bengali
            "jor", "kashi", "shordi", "matha byatha", "durbolota", "pet kharap",
            "জ্বর", "কাশি", "সর্দি", "মাথাব্যথা", "দুর্বলতা"
        ]
    }
}

# -----------------------------------------------------------------------------
# 3. Intelligent Matcher Engine
# -----------------------------------------------------------------------------
def analyze_symptoms(user_message: str, lang: str = "en") -> dict:
    """
    Tokenizes and analyzes medical symptom queries.
    Returns:
      is_emergency (bool)
      emergency_note (str or None)
      matched_specialty (str)
      matched_db_keyword (str)
      matched_reason (str)
      confidence_score (float)
      is_ambiguous (bool)
    """
    cleaned = (user_message or "").strip().lower()

    # Step 1: Emergency Red Flag Detection
    for trig in EMERGENCY_TRIGGERS:
        if trig in cleaned:
            return {
                "is_emergency": True,
                "emergency_note": (
                    "জরুরি সতর্কতা: তীব্র বুকে ব্যথা, শ্বাসকষ্ট বা গুরুতর ট্রমা অবিলম্বে জরুরি চিকিৎসার দাবি রাখে। ১০৮ অথবা ১১২ নম্বরে অ্যাম্বুলেন্স ডাকুন।"
                    if lang == "bn" else
                    "आपातकालीन चेतावनी: सीने में तेज दर्द, सांस लेने में गंभीर तकलीफ या बेहोशी गंभीर आपात स्थिति का संकेत हो सकती है। तुरंत 108 या 112 डायल करें।"
                    if lang == "hi" else
                    "URGENT MEDICAL ADVISORY: Acute chest pain, shortness of breath, sudden weakness, or trauma requires immediate emergency evaluation. Do not wait for a clinic appointment. Call emergency ambulance (108 / 112) or reach North Bengal Medical College Trauma Center immediately."
                ),
                "matched_specialty": "Cardiologist",
                "matched_db_keyword": "Cardiologist",
                "matched_reason": "Acute emergency triage / Trauma center evaluation.",
                "confidence_score": 1.0,
                "is_ambiguous": False
            }

    # Step 2: Multilingual N-gram / Keyword Scoring
    scores = {}
    for spec_name, data in SPECIALTY_KNOWLEDGE_BASE.items():
        score = 0
        for kw in data["keywords"]:
            kw_clean = kw.lower()
            if kw_clean in cleaned:
                # Longer phrases get higher weight (e.g. "skin specialist" vs "skin")
                score += len(kw_clean.split()) * 2 + 1

        scores[spec_name] = score

    # Find highest scoring specialty
    sorted_specs = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    best_spec, best_score = sorted_specs[0]

    if best_score > 0:
        spec_info = SPECIALTY_KNOWLEDGE_BASE[best_spec]
        reason_text = spec_info["reasons"].get(lang, spec_info["reasons"]["en"])
        confidence = min(0.95, round(best_score / 5.0, 2))
        return {
            "is_emergency": False,
            "emergency_note": None,
            "matched_specialty": spec_info["display_name"],
            "matched_db_keyword": spec_info["db_keyword"],
            "matched_reason": reason_text,
            "confidence_score": max(0.65, confidence),
            "is_ambiguous": False
        }

    # Step 3: Ambiguous or Unsupported Query Fallback
    fallback_info = SPECIALTY_KNOWLEDGE_BASE["General Physician"]
    return {
        "is_emergency": False,
        "emergency_note": None,
        "matched_specialty": fallback_info["display_name"],
        "matched_db_keyword": fallback_info["db_keyword"],
        "matched_reason": (
            "আপনার প্রশ্নের জন্য নির্দিষ্ট লক্ষণ সনাক্ত করা যায়নি। প্রাথমিক চিকিৎসার জন্য জেনারেল ফিজিশিয়ানের সাথে পরামর্শ করার পরামর্শ দেওয়া হচ্ছে।"
            if lang == "bn" else
            "आपके लक्षण किसी विशिष्ट विभाग से स्पष्ट रूप से मेल नहीं खा रहे हैं। प्राथमिक जांच के लिए जनरल फिजिशियन (General Physician) से परामर्श लें।"
            if lang == "hi" else
            "No specific organ or focal symptom was detected. For general health assessment, consulting a verified General Physician in Siliguri is recommended."
        ),
        "confidence_score": 0.40,
        "is_ambiguous": True
    }

# -----------------------------------------------------------------------------
# 4. Database Doctor Lookup & Location Ranking
# -----------------------------------------------------------------------------
def find_matching_doctors(db_keyword: str, user_lat=None, user_lng=None, limit: int = 1):
    """
    Queries verified Siliguri doctors matching the triage specialty.
    Sorts by real-time Haversine distance if coordinates are available, else rating.
    """
    # Use ILIKE filter to catch composite specialties (e.g. 'Orthopedic Surgeon', 'Gynecologist & Obstetrician')
    query = Doctor.query.filter(
        Doctor.specialty.ilike(f"%{db_keyword}%"),
        Doctor.verification_status == True
    )

    doctors = query.all()

    # Fallback to general physician if no specific specialty doctors currently in DB
    if not doctors:
        doctors = Doctor.query.filter_by(verification_status=True).limit(2).all()

    if not doctors:
        return []

    # Sort by actual distance if coordinates available
    if user_lat is not None and user_lng is not None:
        try:
            u_lat = float(user_lat)
            u_lng = float(user_lng)
            doctors.sort(
                key=lambda d: calculate_haversine_distance(u_lat, u_lng, d.latitude, d.longitude) or 999.0
            )
        except (ValueError, TypeError):
            doctors.sort(key=lambda d: d.rating, reverse=True)
    else:
        doctors.sort(key=lambda d: d.rating, reverse=True)

    result = []
    for doc in doctors[:limit]:
        calc_dist = calculate_haversine_distance(user_lat, user_lng, doc.latitude, doc.longitude)
        dist = calc_dist if calc_dist is not None else doc.distance_km

        origin_lat = user_lat or SILIGURI_DEFAULT_COORDS["lat"]
        origin_lng = user_lng or SILIGURI_DEFAULT_COORDS["lng"]

        directions_url = (
            f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"
            f"&route={origin_lat}%2C{origin_lng}%3B{doc.latitude}%2C{doc.longitude}"
        )

        result.append({
            "id": doc.id,
            "name": doc.name,
            "specialty": doc.specialty,
            "clinic": doc.clinic_name,
            "locality": doc.locality,
            "address": doc.clinic_address,
            "distance_km": dist,
            "phone": doc.phone,
            "fee": f"₹{doc.consultation_fee}" if doc.consultation_fee else "₹500",
            "rating": doc.rating,
            "available_today": doc.available_today,
            "directions_url": directions_url
        })

    return result

# -----------------------------------------------------------------------------
# 5. Quick-Commerce Medicine & Diagnostic Test Discovery Helpers
# -----------------------------------------------------------------------------
def find_matching_products(user_msg: str, limit: int = 3):
    """
    Finds relevant medicines and healthcare supplies in the catalogue based on symptom queries.
    Uses case-insensitive keywords and category associations with strict clinical disclaimers.
    """
    try:
        from models import Product
    except ImportError:
        return []

    msg = (user_msg or "").lower()
    keywords_map = [
        (["fever", "bukhar", "jwar", "temperature", "body pain", "headache", "sar dard", "matha byatha"], ["Fever & Pain Relief"]),
        (["cough", "khansi", "kashi", "phlegm", "cold", "sardi", "thanda", "sneezing", "asthma", "breath"], ["Respiratory, Cough & Allergy"]),
        (["acidity", "gas", "pet dard", "indigestion", "heartburn", "vomit", "loose motion", "diarrhea", "dehydration"], ["Digestive & Acidity"]),
        (["sugar", "diabetes", "blood sugar", "glucose", "insulin"], ["Diabetes Care"]),
        (["blood pressure", "bp", "hypertension", "heart", "cholesterol"], ["Cardiac & Blood Pressure"]),
        (["rash", "itching", "khujli", "fungal", "skin", "eczema", "burn", "cut", "wound", "antiseptic"], ["Skin & Antiseptics"]),
        (["weakness", "vitamin", "calcium", "fatigue", "tired", "immunity", "energy"], ["Vitamins & Supplements"]),
        (["thermometer", "bp monitor", "bandage", "first aid"], ["First Aid & Devices"])
    ]

    matched_categories = []
    for trigger_words, cats in keywords_map:
        if any(w in msg for w in trigger_words):
            matched_categories.extend(cats)

    matched_products = []
    if matched_categories:
        matched_products = Product.query.filter(
            Product.category.in_(matched_categories),
            Product.is_active == True
        ).limit(limit).all()

    # If no category match, try direct name/generic search
    if not matched_products:
        clean_words = [w for w in re.split(r'\W+', msg) if len(w) > 3]
        for w in clean_words:
            prods = Product.query.filter(
                (Product.name.ilike(f"%{w}%")) | (Product.generic_name.ilike(f"%{w}%"))
            ).limit(limit).all()
            if prods:
                matched_products = prods
                break

    return [p.to_dict() for p in matched_products[:limit]]

def find_matching_lab_tests(user_msg: str, limit: int = 2):
    """
    Finds relevant diagnostic tests in Siliguri based on symptom or inquiry keywords.
    """
    try:
        from models import LabTest
    except ImportError:
        return []

    msg = (user_msg or "").lower()
    tests_map = [
        (["blood", "infection", "cbc", "hemoglobin", "platelet", "fever check"], ["LAB-CBC"]),
        (["cholesterol", "lipid", "heart", "cardiac", "chest"], ["LAB-LIPID"]),
        (["sugar", "diabetes", "hba1c", "glucose"], ["LAB-HBA1C"]),
        (["liver", "jaundice", "sgpt", "sgot", "bilirubin"], ["LAB-LFT"]),
        (["kidney", "creatinine", "urea", "urine", "rft", "kft"], ["LAB-KFT"]),
        (["thyroid", "tsh", "weight gain", "weight loss", "hormone"], ["LAB-THYROID"]),
        (["vitamin d", "bone", "joint", "rickets"], ["LAB-VIT-D"]),
        (["vitamin b12", "tingling", "nerve", "numbness"], ["LAB-VIT-B12"]),
        (["full body", "master health", "routine checkup", "executive", "complete test"], ["LAB-FULL-BODY"])
    ]

    test_codes = []
    for trigger_words, codes in tests_map:
        if any(w in msg for w in trigger_words):
            test_codes.extend(codes)

    if test_codes:
        tests = LabTest.query.filter(LabTest.test_code.in_(test_codes), LabTest.is_active == True).limit(limit).all()
    else:
        tests = LabTest.query.filter_by(is_active=True).limit(limit).all()

    return [t.to_dict() for t in tests[:limit]]

