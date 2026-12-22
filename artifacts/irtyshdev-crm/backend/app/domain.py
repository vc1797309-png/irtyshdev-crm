from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from base64 import urlsafe_b64encode

from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .media import plan_asset_url
from .models import Activity, Booking, Client, Deal, DealTimeline, Property


DEMO_USERS: dict[str, dict[str, str]] = {
    "admin": {
        "id": "demo-admin",
        "email": "admin@irtyshdev.ru",
        "name": "Александр Воронов",
        "role": "admin",
        "agency": "Иртыш Девелопмент",
    },
    "manager": {
        "id": "demo-manager",
        "email": "manager@irtyshdev.ru",
        "name": "Мария Соколова",
        "role": "manager",
        "agency": "Иртыш Девелопмент",
    },
    "realtor": {
        "id": "demo-realtor",
        "email": "realtor@omskrealty.ru",
        "name": "Екатерина Петрова",
        "role": "realtor",
        "agency": "Агентство «Ключ»",
    },
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def current_user(request: Request) -> dict[str, str]:
    user = request.session.get("user")
    if not isinstance(user, dict) or user.get("role") not in DEMO_USERS:
        raise HTTPException(status_code=401, detail="Войдите в демо-профиль.")
    return user


def require_role(user: dict[str, str], *roles: str) -> None:
    if user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="Недостаточно прав для этого действия.")


def add_activity(
    db: Session,
    user: dict[str, str],
    action: str,
    subject: str,
    *,
    commit: bool = False,
) -> Activity:
    event = Activity(
        actor_id=user.get("id", "system"),
        actor_name=user.get("name", "Система"),
        action=action,
        subject=subject,
        created_at=utcnow(),
    )
    db.add(event)
    if commit:
        db.commit()
        db.refresh(event)
    return event


def expire_oral_bookings(db: Session) -> None:
    now = utcnow()
    expired = db.scalars(
        select(Booking).where(
            Booking.status == "active",
            Booking.kind == "oral",
            Booking.expires_at.is_not(None),
            Booking.expires_at <= now,
        )
    ).all()
    for booking in expired:
        booking.status = "expired"
        property_obj = db.get(Property, booking.property_id)
        if property_obj and property_obj.status == "oral_hold":
            property_obj.status = "available"
    if expired:
        db.commit()


def normalize_client_name(name: str) -> str:
    return " ".join(name.strip().casefold().split())


def phone_last4(phone_or_last4: str) -> str:
    digits = re.sub(r"\D", "", phone_or_last4)
    if len(digits) < 4:
        raise HTTPException(status_code=400, detail="Укажите номер или последние четыре цифры телефона.")
    return digits[-4:]


def client_fingerprint(name: str, last4: str, *, no_phone: bool = False) -> str:
    suffix = "no-phone" if no_phone else last4
    value = f"{normalize_client_name(name)}|{suffix}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _phone_cipher() -> Fernet:
    secret = os.environ.get("SESSION_SECRET", "local-only-irtyshdev-crm-secret")
    key = urlsafe_b64encode(hashlib.sha256(f"{secret}:client-phone".encode("utf-8")).digest())
    return Fernet(key)


def encrypt_phone(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 7:
        return None
    return _phone_cipher().encrypt(digits.encode("utf-8")).decode("ascii")


def decrypt_phone(value: str | None) -> str | None:
    if not value:
        return None
    try:
        digits = _phone_cipher().decrypt(value.encode("ascii")).decode("utf-8")
    except Exception:
        return None
    if len(digits) == 11 and digits.startswith("7"):
        return f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
    if len(digits) == 11 and digits.startswith("8"):
        return f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
    return f"•••• {digits[-4:]}"


def get_or_create_client(
    db: Session,
    name: str,
    phone_or_last4: str | None = None,
) -> Client:
    clean_name = " ".join(name.strip().split())
    if len(clean_name) < 2:
        raise HTTPException(status_code=400, detail="Укажите имя клиента.")
    if phone_or_last4:
        last4 = phone_last4(phone_or_last4)
        fingerprint = client_fingerprint(clean_name, last4)
        phone_display = f"•••• {last4}"
        phone_encrypted = encrypt_phone(phone_or_last4)
    else:
        last4 = "0000"
        fingerprint = client_fingerprint(clean_name, last4, no_phone=True)
        phone_display = "не указан"
        phone_encrypted = None

    existing = db.scalar(select(Client).where(Client.fingerprint == fingerprint))
    if existing:
        if phone_encrypted and not existing.phone_encrypted:
            existing.phone_encrypted = phone_encrypted
        return existing

    client = Client(
        name=clean_name,
        normalized_name=normalize_client_name(clean_name),
        fingerprint=fingerprint,
        phone_last4=last4,
        phone_display=phone_display,
        phone_encrypted=phone_encrypted,
        created_at=utcnow(),
    )
    db.add(client)
    db.flush()
    return client


def serialize_property(
    db: Session,
    property_obj: Property,
    user: dict[str, str] | None = None,
    *,
    detail: bool = False,
) -> dict[str, Any]:
    project = property_obj.project
    area = float(property_obj.area)
    area_unit = "сот." if property_obj.property_type == "land" else "м²"
    price_per_unit = round(property_obj.price / area) if area else 0
    result: dict[str, Any] = {
        "id": property_obj.id,
        "code": property_obj.code,
        "projectId": property_obj.project_id,
        "projectName": project.name if project else "",
        "type": property_obj.property_type,
        "status": property_obj.status,
        "area": area,
        "areaUnit": area_unit,
        "price": property_obj.price,
        "pricePerSqm": price_per_unit,
        "pricePerUnit": price_per_unit,
        "floor": property_obj.floor,
        "rooms": property_obj.rooms,
        "section": property_obj.section,
        "planUrl": property_obj.plan_url or plan_asset_url(property_obj.property_type, property_obj.rooms),
        "bookingEndsAt": None,
    }
    booking = db.scalar(
        select(Booking)
        .where(Booking.property_id == property_obj.id, Booking.status == "active")
        .order_by(Booking.created_at.desc())
        .limit(1)
    )
    if booking and booking.kind == "oral" and booking.expires_at:
        result["bookingEndsAt"] = booking.expires_at.isoformat()

    if detail:
        visible_booking = None
        if user and booking:
            visible_booking = serialize_booking(booking, user, property_obj)
        result["priceHistory"] = [
            {
                "price": item.price,
                "changedAt": item.changed_at.isoformat(),
                "changedBy": item.changed_by,
            }
            for item in property_obj.price_history[:12]
        ]
        result["currentBooking"] = visible_booking
    return result


def effective_booking_expiry(booking: Booking) -> datetime | None:
    if booking.expires_at:
        return booking.expires_at
    if booking.status == "active" and booking.kind == "paid":
        return booking.created_at + timedelta(days=14)
    return None


def serialize_booking(
    booking: Booking,
    user: dict[str, str],
    property_obj: Property | None = None,
) -> dict[str, Any]:
    own_realtor_booking = booking.realtor_id == user.get("id")
    may_see_client = user.get("role") in {"admin", "manager"} or own_realtor_booking
    if may_see_client:
        client_name = booking.client.name
    else:
        client_name = "Клиент другого партнёра"
    expires_at = effective_booking_expiry(booking)
    return {
        "id": booking.id,
        "propertyId": booking.property_id,
        "propertyCode": property_obj.code if property_obj else booking.property.code,
        "clientName": client_name,
        "kind": booking.kind,
        "status": booking.status,
        "expiresAt": expires_at.isoformat() if expires_at else None,
        "createdAt": booking.created_at.isoformat(),
        "createdBy": booking.created_by_name,
        "realtorName": booking.realtor_name,
    }


def serialize_deal(deal: Deal) -> dict[str, Any]:
    return {
        "id": deal.id,
        "clientName": deal.client.name,
        "propertyId": deal.property_id,
        "propertyCode": deal.property.code,
        "amount": deal.amount,
        "commissionPercent": float(deal.commission_percent),
        "commissionApproved": deal.commission_approved,
        "stage": deal.stage,
        "updatedAt": deal.updated_at.isoformat(),
        "realtorName": deal.realtor_name,
        "timeline": [
            {
                "id": event.id,
                "action": event.action,
                "subject": event.subject,
                "createdAt": event.created_at.isoformat(),
                "userName": event.user_name,
            }
            for event in deal.timeline[:12]
        ],
    }


def add_deal_timeline(
    db: Session,
    deal: Deal,
    user: dict[str, str],
    action: str,
    subject: str,
) -> None:
    db.add(
        DealTimeline(
            deal_id=deal.id,
            action=action,
            subject=subject,
            user_name=user.get("name", "Система"),
            created_at=utcnow(),
        )
    )
