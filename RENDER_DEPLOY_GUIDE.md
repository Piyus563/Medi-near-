# MediNear AI — Render Deployment Guide (Step-by-Step)

यह गाइड आपको **Render (render.com)** पर MediNear AI वेब एप्लीकेशन को 100% फ्री और आसानी से डिप्लॉय करने में मदद करेगी।

---

## 🛠️ क्या-क्या सेटअप तैयार किया गया है?

1. **[`render.yaml`](file:///c:/Users/user/Desktop/MediNear%20AI%20%E2%80%93%20Smart%20Healthcare%20and%20Doctor%20Finder/render.yaml)** — Render Blueprint कॉन्फ़िगरेशन (ऑटोमैटिक 1-Click डिप्लॉयमेंट के लिए)।
2. **[`build.sh`](file:///c:/Users/user/Desktop/MediNear%20AI%20%E2%80%93%20Smart%20Healthcare%20and%20Doctor%20Finder/build.sh)** — Render पर डिपेंडेंसीज इंस्टॉल करने की स्क्रिप्ट (`pip install -r requirements.txt`)।
3. **[`Procfile`](file:///c:/Users/user/Desktop/MediNear%20AI%20%E2%80%93%20Smart%20Healthcare%20and%20Doctor%20Finder/Procfile)** — Production WSGI Server कमांड (`web: gunicorn app:app`)।
4. **[`requirements.txt`](file:///c:/Users/user/Desktop/MediNear%20AI%20%E2%80%93%20Smart%20Healthcare%20and%20Doctor%20Finder/requirements.txt)** — `gunicorn` और `psycopg2-binary` (PostgreSQL सपोर्ट) जोड़ दिया गया है।
5. **[`app.py`](file:///c:/Users/user/Desktop/MediNear%20AI%20%E2%80%93%20Smart%20Healthcare%20and%20Doctor%20Finder/app.py)** — Render के PostgreSQL `postgres://` URL को SQLAlchemy 2.0 `postgresql://` में ऑटो-कन्वर्ट करने का फिक्स जोड़ा गया है।

---

## 🚀 तरीका 1: Render Dashboard से Manual Setup (सबसे आसान)

### Step 1: Code को GitHub पर Push करें
अगर आपका कोड अभी तक GitHub पर नहीं है, तो टर्मिनल में ये कमांड्स चलाएं:
```bash
git add .
git commit -m "Setup Render deployment configuration"
git push origin main
```

---

### Step 2: Render पर नया Web Service बनाएं
1. [dashboard.render.com](https://dashboard.render.com) पर जाएं और लॉगिन करें।
2. **"New +"** बटन पर क्लिक करें और **"Web Service"** चुनें।
3. अपना GitHub Repository (`Medi-near-`) कनेक्ट करें।

---

### Step 3: Render सेटिंग्स भरें
नीचे दिए गए वैल्यूज भरें:

| Setting | Value |
|---|---|
| **Name** | `medinear-ai` (या कोई भी नाम) |
| **Region** | `Singapore` (भारत/सिलीगुड़ी के सबसे पास और फास्ट) |
| **Branch** | `main` |
| **Root Directory** | *(खाली छोड़ दें / leave blank)* |
| **Runtime** | `Python 3` |
| **Build Command** | `./build.sh` (या `pip install -r requirements.txt`) |
| **Start Command** | `gunicorn app:app` |
| **Instance Type** | `Free` |

---

### Step 4: Environment Variables जोड़ें
पेज के नीचे **"Advanced"** या **"Environment Variables"** सेक्शन में जाएं और ये कीज (Keys) जोड़ें:

* **`PYTHON_VERSION`** : `3.12.0`
* **`SECRET_KEY`** : कोई भी सुरक्षित रैंडम स्ट्रिंग (जैसे: `medinear-secret-key-2026-prod-siliguri`)
* **`FLASK_ENV`** : `production`
* **`FLASK_DEBUG`** : `0`

---

### Step 5: "Create Web Service" पर क्लिक करें!
* Render अपने आप `build.sh` चलाएगा, डिपेंडेंसीज इंस्टॉल करेगा और `gunicorn app:app` से सर्वर स्टार्ट कर देगा।
* 2-3 मिनट में आपकी लाइव वेबसाइट का URL मिल जाएगा (उदा. `https://medinear-ai.onrender.com`)!

---

## ⚡ तरीका 2: Render Blueprint (1-Click Setup)

अगर आप `render.yaml` का उपयोग करना चाहते हैं:
1. Render Dashboard पर जाएं: **New +** -> **Blueprint**.
2. अपनी GitHub रिपॉजिटरी चुनें।
3. Render अपने आप `render.yaml` डिटेक्ट कर लेगा और सभी सेटिंग्स व Environment Variables ऑटो-कॉन्फ़िगर कर देगा।
4. **Apply** पर क्लिक करें!

---

## 🗄️ डेटाबेस (Database) के विकल्प:

1. **Default (SQLite)**:
   * आपको कोई अलग डेटाबेस सेटअप करने की आवश्यकता नहीं है।
   * `app.py` अपने आप स्टार्टअप पर SQLite डेटाबेस बनाएगा और सिलीगुड़ी के डॉक्टर्स, हॉस्पिटल्स, फ़ार्मेसी और मेडिसिन का डेटा सीड (seed) कर देगा।

2. **Render Managed PostgreSQL (वैकल्पिक / Optional)**:
   * अगर आप परमानेंट PostgreSQL डेटाबेस चाहते हैं:
     1. Render Dashboard पर **New +** -> **PostgreSQL** बनाएं (Free tier)।
     2. उसका **Internal Database URL** कॉपी करें।
     3. अपने Web Service के Environment Variables में `DATABASE_URL` नाम से पेस्ट कर दें।
     4. हमारा कोड अपने आप टेबल और डेटा सीड कर देगा!

---

## 🩺 टेस्ट और वेरिफिकेशन (Credentials):

डिप्लॉय होने के बाद आप इन डेमो अकाउंट्स से टेस्ट कर सकते हैं:
* **Admin Console** (`/admin`):
  * Email: `admin@example.com`
  * Password: *(डेमो पासवर्ड या नया रजिस्टर करें)*
* **Pharmacy Dashboard** (`/pharmacy-dashboard`):
  * Email: `pharmacy@example.com`
* **Delivery Dashboard** (`/delivery-dashboard`):
  * Email: `delivery@example.com`
* **Patient / Customer**:
  * Email: `patient@example.com`
  * या नया अकाउंट `/register` पर तुरंत बना सकते हैं।
