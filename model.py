"""
MediNear AI 3.0 — Database Model Interface (model.py / models.py)
Provides direct and backward-compatible access to all SQLAlchemy database models and utilities.
"""

from models import (
    db,
    User,
    Doctor,
    Hospital,
    Pharmacy,
    MedicineInventory,
    Product,
    PharmacyInventory,
    Cart,
    CartItem,
    Prescription,
    Order,
    OrderItem,
    FulfilmentGroup,
    DeliveryAssignment,
    OrderEvent,
    Payment,
    PaymentEvent,
    Laboratory,
    LabTest,
    LabBooking,
    Notification,
    AuditLog,
    Complaint,
    Favorite,
    log_audit_event,
    Appointment,
    Address,
    seed_database,
    ensure_schema_migrations,
    get_utc_now,
    calculate_haversine_distance,
    SILIGURI_DEFAULT_COORDS,
    SILIGURI_LOCALITIES
)

__all__ = [
    "db",
    "User",
    "Doctor",
    "Hospital",
    "Pharmacy",
    "MedicineInventory",
    "Product",
    "PharmacyInventory",
    "Cart",
    "CartItem",
    "Prescription",
    "Order",
    "OrderItem",
    "FulfilmentGroup",
    "DeliveryAssignment",
    "OrderEvent",
    "Payment",
    "PaymentEvent",
    "Laboratory",
    "LabTest",
    "LabBooking",
    "Notification",
    "AuditLog",
    "Complaint",
    "Favorite",
    "log_audit_event",
    "Appointment",
    "Address",
    "seed_database",
    "ensure_schema_migrations",
    "get_utc_now",
    "calculate_haversine_distance",
    "SILIGURI_DEFAULT_COORDS",
    "SILIGURI_LOCALITIES"
]

if __name__ == "__main__":
    import sys
    print("=" * 65)
    print(" MediNear AI 3.0 — Model Interface Diagnostics (model.py)")
    print("=" * 65)
    try:
        from app import app
        with app.app_context():
            print(f" [+] Registered Users:       {User.query.count()}")
            print(f" [+] Siliguri Doctors:       {Doctor.query.count()}")
            print(f" [+] Siliguri Hospitals:     {Hospital.query.count()}")
            print(f" [+] Siliguri Pharmacies:    {Pharmacy.query.count()}")
            print(f" [+] Medicine Catalogue:     {Product.query.count()}")
            print(f" [+] Pharmacy Stock Units:   {PharmacyInventory.query.count()}")
            print(f" [+] Diagnostic Labs:        {Laboratory.query.count()}")
            print(f" [+] Lab Tests Menu:         {LabTest.query.count()}")
            print(f" [+] Total Orders:           {Order.query.count()}")
            print(f" [+] Total Appointments:     {Appointment.query.count()}")
            print("\n [SUCCESS] All MediNear AI 3.0 models loaded and verified successfully.")
    except Exception as e:
        print(f" [ERROR] Could not inspect database models: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
