# MediNear AI 3.0 — Hyperlocal Healthcare Super App (Siliguri Region)

[![Python 3.12](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Flask 3.0](https://img.shields.io/badge/flask-3.0-green.svg)](https://flask.palletsprojects.com/)
[![SQLite / PostgreSQL](https://img.shields.io/badge/database-SQLite%20%7C%20PostgreSQL-blueviolet.svg)](https://www.sqlite.org/)
[![Tests Passing](https://img.shields.io/badge/pytest-25%20passed-brightgreen.svg)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A full-stack, hyper-local healthcare super-app prototype inspired by quick-commerce platforms, custom-tailored for **Siliguri, West Bengal, India**.

MediNear AI combines:
1. **Quick-Commerce Medicine Shopping**: Fast medicine catalogue discovery with 30-45 minute express delivery estimation.
2. **Hyperlocal Pharmacy Discovery**: Proximity-aware search with stock verification across Siliguri.
3. **Pharmacy Partner & Inventory Engine**: Live stock adjustments, reorder alerts, order packing, and Rx verification.
4. **Cart, Checkout & Order Processing**: Multi-pharmacy fulfillment grouping, server-side price calculation, and transactional stock reservation.
5. **Order Fulfilment & Delivery Tracking**: Live order state machine with dispatch routing and customer timeline tracking.
6. **Doctor & Hospital Discovery**: Specialty filtering, GPS Haversine distance calculations, and slot-conflict prevention.
7. **Diagnostic Test Booking**: NABL-accredited pathology test catalogue with doorstep home sample collection.
8. **AI Healthcare Navigation**: Multilingual symptom triage (English, Hindi, Hinglish, Bengali), emergency red flags, and doctor/medicine matching.
9. **Role-Based Portals**: Customer, Pharmacy Staff, Delivery Operator, and SuperAdmin dashboards.
10. **Admin Analytics & Governance**: Real-time DB aggregates, actual payment revenue, and provider verification controls.

---

## 🏛️ System Architecture

```
+----------------------------------------------------------------------------------------------------+
|                                    MediNear AI 3.0 Web Client                                      |
|  - Search-First Hero          - Quick-Commerce Medicine Shop   - Sticky Cart Summary               |
|  - Leaflet / OpenStreetMap    - Real-time Order Tracker Stepper - Multilingual AI Assistant Triage  |
+----------------------------------------------------------------------------------------------------+
                                                  │
                                                  ▼
+----------------------------------------------------------------------------------------------------+
|                                      Flask 3.0 Application Layer                                   |
|  - Role-Based Access Control: Customer, Pharmacy Staff, Delivery Rider, Healthcare Admin           |
|  - Session & Persistent Carts: Authoritative server price, tax (5%), and express delivery fees     |
|  - Transactional Inventory Lock: with_for_update() stock reservation prevents overselling          |
|  - Prescription Privacy: Private instance storage outside public static web directory             |
|  - Natural Language AI Assistant: Emergency red-flag detection, specialty routing, and safe OTC med|
+----------------------------------------------------------------------------------------------------+
                                                  │
                                                  ▼
+----------------------------------------------------------------------------------------------------+
|                                   Relational Database Models                                       |
|  - Users & Roles (5 Roles)    - Products & PharmacyInventory    - Orders & FulfilmentGroups        |
|  - Doctors & Appointments     - Prescriptions (Private Vault)   - DeliveryAssignments & POD        |
|  - Hospitals (24/7 Trauma)    - Laboratories & LabBookings      - Notifications & OrderEvents      |
+----------------------------------------------------------------------------------------------------+
```

---

## 🌟 Core Modules & Technical Specifications

### 1. 🛍️ Quick-Commerce Medicine Shopping & Inventory Engine
- **Catalogue Search**: Case-insensitive and substring search across product names, generic formulations, brands, and categories.
- **Stock Reservation**: When a customer places an order, `PharmacyInventory.reserved_quantity` increments atomically. Available stock is calculated as `stock_quantity - reserved_quantity`.
- **Cancellation Restoral**: Order cancellation automatically releases reserved stock back to active inventory.
- **Permanent Stock Deduction**: When delivery is marked `DELIVERED`, actual `stock_quantity` is permanently deducted.

### 2. 📍 Siliguri Hyperlocal Location Engine
- **Configured Corridors**: Calibrated for Siliguri (`26.7271° N, 88.4312° E`), supporting:
  *Sevoke Road, Hill Cart Road, Pradhan Nagar, Matigara, Salugara, Bhaktinagar, Hakim Para, Champasari, Shiv Mandir, Bagdogra*.
- **Reverse Geocoding**: Closest Siliguri locality matching with OpenStreetMap Nominatim integration.
- **Dynamic Radius Filtering**: Configurable search radius (`2 km`, `5 km`, `10 km`, and `20 km`) using spherical Haversine distance.

### 3. 🔄 Order Fulfilment State Machine
The system implements an explicit order lifecycle:
```
CART ──► PENDING_VERIFICATION (if Rx required) ──► PLACED ──► ACCEPTED ──► PREPARING ──► READY_FOR_PICKUP ──► DISPATCHED ──► DELIVERED
  │                                                  │                                                                        ▲
  └────────► CANCELLED ◄─────────────────────────────┴────────────────────────────────────────────────────────────────────────┘
```
- Every state transition emits an `OrderEvent` audit log and sends an in-app `Notification` to the customer.

### 4. 🛵 Delivery Operations Console
- Assigned order fulfillment queue for delivery riders.
- Pickup pharmacy address and customer delivery location with OpenStreetMap directions.
- Delivery lifecycle: `ARRIVED_AT_PHARMACY` &rarr; `PICKED_UP` &rarr; `OUT_FOR_DELIVERY` &rarr; `DELIVERED`.
- Proof-of-delivery (POD) signature / recipient handover confirmation.

### 5. 🔒 Secure Prescription Workflow
- Private storage located in `instance/uploads/prescriptions/` (isolated from public `/static/`).
- Only the prescription owner, authorized pharmacy staff, or administrators can view uploaded documents.
- Reviewer actions: `APPROVED`, `REJECTED`, or `INFO_REQUIRED` with pharmacist audit notes.
- Scheduled medicines are blocked from checkout without an approved or queued prescription.

### 6. 🧪 Diagnostic Pathology Testing
- Test catalogue covering Blood tests, Diabetic profiles, Thyroid care, Lipid panels, and Full Body Checkups.
- Doorstep home sample collection scheduling or lab walk-in option.
- Automatic booking reference generation (`MN-LAB-XXXX`) and status tracking.

### 7. 🤖 Multilingual AI Healthcare Navigation
- Natural language query understanding in **English**, **Hinglish**, **Hindi**, and **Bengali**:
  - *"Mujhe skin specialist chahiye"* &rarr; **Dermatologist**
  - *"Severe chest pain and shortness of breath"* &rarr; **Cardiovascular Emergency Red Flag (Calls 108 / NBMCH)**
- Links suggested specialties to nearest verified doctors and relevant OTC healthcare medicines.
- Strict non-prescriptive disclaimers and offline-safe fallback execution.

---

## 📑 Complete Page Directory

| Page | URL Route | Template | Role / Access |
|---|---|---|---|
| **Homepage** | `/` | `templates/index.html` | Public |
| **Medicine Shop** | `/medicines` | `templates/medicines.html` | Public |
| **Medicine Details** | `/medicine/<id>` | `templates/medicine_details.html` | Public |
| **Cart** | `/cart` | `templates/cart.html` | Public / Session |
| **Checkout** | `/checkout` | `templates/checkout.html` | Authenticated Patient |
| **Order Tracking** | `/order/<ref>` | `templates/order_tracking.html` | Owner / Staff / Admin |
| **Order History** | `/orders` | `templates/orders.html` | Authenticated Patient |
| **Prescriptions Vault** | `/prescriptions` | `templates/prescriptions.html` | Authenticated Patient |
| **Doctor Finder** | `/doctors` | `templates/doctors.html` | Public |
| **Doctor Details** | `/doctor/<id>` | `templates/doctor_details.html` | Public |
| **Hospital Locator** | `/hospitals` | `templates/hospitals.html` | Public |
| **Pharmacy Finder** | `/pharmacies` | `templates/pharmacies.html` | Public |
| **Lab Tests Catalogue** | `/lab-tests` | `templates/lab_tests.html` | Public |
| **Lab Test Details** | `/lab-test/<id>` | `templates/lab_test_details.html` | Public |
| **AI Assistant** | `/ai-assistant` | `templates/ai_assistant.html` | Public |
| **Patient Portal** | `/dashboard` | `templates/dashboard.html` | Patient / Visitor Demo |
| **Notifications** | `/notifications` | `templates/notifications.html` | Authenticated Patient |
| **Pharmacy Console** | `/pharmacy-dashboard` | `templates/pharmacy_dashboard.html` | Pharmacy Staff / Admin |
| **Delivery Console** | `/delivery-dashboard` | `templates/delivery_dashboard.html` | Delivery Rider / Admin |
| **Admin Operations** | `/admin` | `templates/admin.html` | SuperAdmin |
| **Medical Disclaimer** | `/disclaimer` | `templates/disclaimer.html` | Public |
| **Privacy Policy** | `/privacy` | `templates/privacy.html` | Public |
| **About Project** | `/about` | `templates/about.html` | Public |
| **Contact Us** | `/contact` | `templates/contact.html` | Public |

---

## 🚀 Local Development Setup (Windows Compatible)

### Prerequisites
- Python 3.10+ (tested on Python 3.12)
- Git

### 1. Clone & Enter Project Directory
```powershell
git clone https://github.com/Piyus563/Medi-near-.git
cd "MediNear AI – Smart Healthcare and Doctor Finder"
```

### 2. Create Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\activate
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Configure Environment
```powershell
copy .env.example .env
```

### 5. Run Local Server
```powershell
python app.py
```
Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser. The application initializes SQLite in `instance/medinear.db` and automatically seeds demonstration data on first startup.

### Pre-Seeded Demonstration Accounts:
- **Admin**: `admin@medinear.ai` / `AdminSecret#2026`
- **Customer Patient**: `patient@example.com` / `password123`
- **Pharmacy Staff**: `pharmacy@medinear.ai` / `password123`
- **Delivery Operator**: `rider@medinear.ai` / `password123`

---

## 🧪 Automated Testing Suite

All tests execute against isolated temporary in-memory databases and never modify the local development database.

### Run Full Test Suite (25 Tests)
```powershell
python -m pytest tests/ -v
```

### Run Standalone Backend & Siliguri GIS Test Suite (7 Phases)
```powershell
python test_backend.py
```

### Run Specific Test Suites
```powershell
# Core routes, security, appointments & provider moderation (16 tests)
python -m pytest tests/test_app.py -v

# E-commerce, cart, checkout, state machine, delivery & labs (9 tests)
python -m pytest tests/test_superapp.py -v
```

---

## 🚢 Production Deployment Architecture (PostgreSQL & Gunicorn)

### 1. Production Database Configuration
For PostgreSQL in production, set the `DATABASE_URL` environment variable:
```bash
export DATABASE_URL="postgresql://medinear_user:secure_password@db-host:5432/medinear_prod"
```

### 2. Gunicorn WSGI Execution
Start the production WSGI server with worker processes:
```bash
gunicorn --workers 4 --bind 0.0.0.0:5000 --timeout 60 app:app
```

### 3. Nginx Reverse Proxy Configuration Snippet
```nginx
server {
    listen 80;
    server_name medinear.ai www.medinear.ai;

    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## 🛡️ Medical Disclaimer & Regulatory Notice
MediNear AI is an informational discovery, triage, and delivery navigation prototype. It does **not** provide formal medical advice, clinical diagnoses, or prescription generation. All pharmaceutical items are dispensed exclusively by licensed retail pharmacy partners in accordance with the Drugs and Cosmetics Act. In an acute medical emergency, contact national emergency helplines **108** or **112**, or proceed directly to North Bengal Medical College and Hospital (NBMCH), Siliguri.
