from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    Integer,
    Boolean,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def utc_now():
    return datetime.now(timezone.utc)


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True)
    vendor_code = Column(String(50), unique=True, nullable=False)
    name = Column(String(200), nullable=False)
    gstin = Column(String(15), unique=True, nullable=False)
    email = Column(String(200))
    bank_account = Column(String(50), nullable=False)
    ifsc = Column(String(20), nullable=False)
    status = Column(String(30), default="ACTIVE", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True)
    po_number = Column(String(50), unique=True, nullable=False)

    vendor_id = Column(
        Integer, ForeignKey("vendors.id"), nullable=False
    )

    order_date = Column(String(10), nullable=False)
    currency = Column(String(3), default="INR", nullable=False)
    total_amount = Column(Integer, nullable=False)
    status = Column(String(30), default="OPEN", nullable=False)

    __table_args__ = (
        CheckConstraint("total_amount >= 0"),
    )


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"

    id = Column(Integer, primary_key=True)

    po_id = Column(
        Integer, ForeignKey("purchase_orders.id"), nullable=False
    )

    item_code = Column(String(50), nullable=False)
    description = Column(String(300), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Integer, nullable=False)
    tax_rate_bps = Column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("unit_price >= 0"),
        CheckConstraint("tax_rate_bps >= 0"),
        UniqueConstraint("po_id", "item_code"),
    )


class GoodsReceipt(Base):
    __tablename__ = "goods_receipts"

    id = Column(Integer, primary_key=True)
    receipt_number = Column(String(50), nullable=False)

    po_item_id = Column(
        Integer,
        ForeignKey("purchase_order_items.id"),
        nullable=False
    )

    received_quantity = Column(Integer, nullable=False)
    receipt_date = Column(String(10), nullable=False)

    __table_args__ = (
        CheckConstraint("received_quantity > 0"),
        UniqueConstraint("receipt_number", "po_item_id"),
    )


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True)
    invoice_number = Column(String(100), nullable=False)

    vendor_id = Column(
        Integer, ForeignKey("vendors.id"), nullable=False
    )

    po_id = Column(
        Integer, ForeignKey("purchase_orders.id")
    )

    invoice_date = Column(String(10), nullable=False)
    currency = Column(String(3), default="INR", nullable=False)

    subtotal = Column(Integer, nullable=False)
    tax_amount = Column(Integer, nullable=False)
    total_amount = Column(Integer, nullable=False)

    file_hash = Column(String(64), unique=True, nullable=False)

    status = Column(
        String(30), default="PENDING", nullable=False
    )

    decision_reason = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        UniqueConstraint("vendor_id", "invoice_number"),
        CheckConstraint("subtotal >= 0"),
        CheckConstraint("tax_amount >= 0"),
        CheckConstraint("total_amount >= 0"),
        CheckConstraint("total_amount = subtotal + tax_amount"),
    )


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id = Column(Integer, primary_key=True)

    invoice_id = Column(
        Integer, ForeignKey("invoices.id"), nullable=False
    )

    po_item_id = Column(
        Integer, ForeignKey("purchase_order_items.id")
    )

    description = Column(String(300), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Integer, nullable=False)
    tax_amount = Column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("unit_price >= 0"),
        CheckConstraint("tax_amount >= 0"),
    )


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    id = Column(Integer, primary_key=True)
    run_id = Column(String(100), unique=True, nullable=False)

    invoice_id = Column(
        Integer, ForeignKey("invoices.id")
    )

    filename = Column(String(255), nullable=False)
    file_hash = Column(String(64))
    status = Column(String(30), default="PROCESSING")
    current_stage = Column(String(100))
    result_json = Column(Text)
    error_message = Column(Text)

    processing_time_ms = Column(Integer)

    started_at = Column(
        DateTime(timezone=True), default=utc_now
    )

    completed_at = Column(DateTime(timezone=True))

    # Invoice submission tracking
    invoice_key = Column(String(255), index=True)

    submission_type = Column(
        String(30),
        nullable=False,
        default="UNCLASSIFIED",
        server_default="UNCLASSIFIED"
    )

    supersedes_run_id = Column(
        String(100),
        ForeignKey("processing_runs.run_id")
    )

    superseded = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)

    run_id = Column(
        String(100),
        ForeignKey("processing_runs.run_id"),
        nullable=False
    )

    stage = Column(String(100), nullable=False)
    action = Column(String(100), nullable=False)
    status = Column(String(30), nullable=False)
    message = Column(Text, nullable=False)
    evidence_json = Column(Text)

    created_at = Column(
        DateTime(timezone=True), default=utc_now
    )


class MasterDataEvent(Base):
    __tablename__ = "master_data_events"

    id = Column(Integer, primary_key=True)
    entity_type = Column(String(30), nullable=False)
    entity_id = Column(String(150), nullable=False)
    operation = Column(String(30), nullable=False)
    actor = Column(String(50), nullable=False)
    result = Column(String(20), nullable=False)
    before_json = Column(Text)
    after_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
