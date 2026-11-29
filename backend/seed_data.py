from sqlalchemy import select, func, text

from backend.database import init_db, get_db
from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
)


def seed_database():
    init_db()

    with get_db() as db:

        if db.get_bind().dialect.name != "sqlite":
            raise RuntimeError("Demo seeding supports SQLite only.")

        db.execute(text("BEGIN IMMEDIATE"))

        existing_tables = []

        for table in Base.metadata.sorted_tables:
            record = db.execute(
                select(1).select_from(table).limit(1)
            ).first()

            if record is not None:
                existing_tables.append(table.name)

        if existing_tables:
            return {
                "status": "SKIPPED_EXISTING",
                "existing_tables": existing_tables,
            }

        vendors = [
            {
                "vendor_code": "V001",
                "name": "Bharat Steel Supplies",
                "gstin": "07DEMOA0001A1Z0",
                "email": "accounts@steel.example",
                "bank_account": "DEMO000000001",
                "ifsc": "DEMO0000001",
            },
            {
                "vendor_code": "V002",
                "name": "Precision Components",
                "gstin": "07DEMOA0002A1Z0",
                "email": "accounts@precision.example",
                "bank_account": "DEMO000000002",
                "ifsc": "DEMO0000002",
            },
            {
                "vendor_code": "V003",
                "name": "Metro Electricals",
                "gstin": "07DEMOA0003A1Z0",
                "email": "accounts@metro.example",
                "bank_account": "DEMO000000003",
                "ifsc": "DEMO0000003",
            },
            {
                "vendor_code": "V004",
                "name": "Global Packaging",
                "gstin": "07DEMOA0004A1Z0",
                "email": "accounts@packaging.example",
                "bank_account": "DEMO000000004",
                "ifsc": "DEMO0000004",
            },
            {
                "vendor_code": "V005",
                "name": "National Machinery",
                "gstin": "07DEMOA0005A1Z0",
                "email": "accounts@machinery.example",
                "bank_account": "DEMO000000005",
                "ifsc": "DEMO0000005",
            },
        ]

        vendor_map = {}

        for data in vendors:
            vendor = db.scalar(
                select(Vendor).where(
                    Vendor.vendor_code == data["vendor_code"]
                )
            )

            if vendor is None:
                vendor = Vendor(**data, status="ACTIVE")
                db.add(vendor)
                db.flush()

            vendor_map[vendor.vendor_code] = vendor.id

        orders = [
            ("PO-2026-001", "V001", "STEEL-01",
             "Industrial Steel Sheets", 100, 2000, 100),

            ("PO-2026-002", "V002", "BEARING-01",
             "Industrial Bearings", 200, 1500, 200),

            ("PO-2026-003", "V003", "MOTOR-01",
             "Electric Motors", 20, 15000, 12),

            ("PO-2026-004", "V004", "BOX-01",
             "Packaging Boxes", 1000, 100, 1000),

            ("PO-2026-005", "V005", "SPARE-01",
             "Machine Spare Parts", 50, 10000, 50),

            ("PO-2026-006", "V001", "STEEL-01",
             "Industrial Steel Sheets", 50, 2000, 50),

            ("PO-2026-007", "V002", "BEARING-02",
             "Heavy Duty Bearings", 100, 2500, 0),

            ("PO-2026-008", "V003", "MOTOR-02",
             "Heavy Duty Electric Motors", 10, 25000, 10),
        ]

        for index, order in enumerate(orders, start=1):

            (
                po_number,
                vendor_code,
                item_code,
                description,
                quantity,
                price_rupees,
                received_quantity,
            ) = order

            existing_po = db.scalar(
                select(PurchaseOrder).where(
                    PurchaseOrder.po_number == po_number
                )
            )

            if existing_po is not None:
                continue

            unit_price = price_rupees * 100

            subtotal = quantity * unit_price
            tax = subtotal * 1800 // 10000
            total = subtotal + tax

            po = PurchaseOrder(
                po_number=po_number,
                vendor_id=vendor_map[vendor_code],
                order_date="2026-11-01",
                currency="INR",
                total_amount=total,
                status="OPEN",
            )

            db.add(po)
            db.flush()

            item = PurchaseOrderItem(
                po_id=po.id,
                item_code=item_code,
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                tax_rate_bps=1800,
            )

            db.add(item)
            db.flush()

            if received_quantity > 0:

                receipt = GoodsReceipt(
                    receipt_number=f"GRN-2026-{index:03d}",
                    po_item_id=item.id,
                    received_quantity=received_quantity,
                    receipt_date="2026-11-15",
                )

                db.add(receipt)

        db.flush()

        print("Demo financial dataset initialized.")
        print("-" * 40)

        tables = [
            ("Vendors", Vendor),
            ("Purchase Orders", PurchaseOrder),
            ("Purchase Order Items", PurchaseOrderItem),
            ("Goods Receipts", GoodsReceipt),
        ]

        for label, model in tables:
            count = db.scalar(
                select(func.count()).select_from(model)
            )
            print(f"{label}: {count}")

    print("-" * 40)
    print("PayGuard AI demo database is ready.")

    return {
        "status": "SEEDED",
        "vendors": 5,
        "purchase_orders": 8,
        "purchase_order_items": 8,
        "goods_receipts": 7,
    }


if __name__ == "__main__":
    seed_database()