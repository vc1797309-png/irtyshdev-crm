from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.media import plan_asset_url
from app.models import (
    Activity,
    Booking,
    Client,
    Deal,
    DealTimeline,
    Fixation,
    PriceHistory,
    Project,
    Property,
)


def fingerprint(name: str, last4: str) -> str:
    normalized = " ".join(name.casefold().split())
    return hashlib.sha256(f"{normalized}|{last4}".encode("utf-8")).hexdigest()


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        projects = {
            project.name: project
            for project in db.scalars(select(Project)).all()
        }
        project_specs = [
            {
                "name": "Набережный квартал",
                "kind": "residential",
                "address": "Омск, Центральный округ, ул. Иртышская Набережная",
                "description": "Городской квартал комфорт-класса рядом с набережной Иртыша.",
                "image_url": "/api/irtyshdev/media/images/naberezhny-main.webp",
            },
            {
                "name": "Сосновый берег",
                "kind": "cottage",
                "address": "Омский район, Чернолучинская зона",
                "description": "Коттеджный посёлок у соснового бора с участками и готовыми домами.",
                "image_url": "/api/irtyshdev/media/images/sosnovy-main.webp",
            },
        ]
        for spec in project_specs:
            project = projects.get(spec["name"])
            if project is None:
                project = Project(**spec, created_at=now)
                db.add(project)
                db.flush()
                projects[project.name] = project
            else:
                project.image_url = spec["image_url"]

        city = projects["Набережный квартал"]
        for index in range(40):
            code = f"НК-{index // 10 + 1:02d}-{index % 10 + 1:02d}"
            rooms = (1, 2, 3, 2, 1)[index % 5]
            existing_property = db.scalar(select(Property).where(Property.code == code))
            if existing_property:
                existing_property.plan_url = plan_asset_url(
                    existing_property.property_type,
                    existing_property.rooms,
                )
                continue
            area = Decimal(str((34 + (index * 7 % 52) + (rooms - 1) * 4) / 1.0)).quantize(Decimal("0.01"))
            floor = index % 16 + 1
            price = int(area * Decimal("124000") * (Decimal("1") + Decimal(floor % 5) / Decimal("100")))
            status = (
                "oral_hold" if 30 <= index <= 33
                else "paid_hold" if 34 <= index <= 36
                else "sold" if index >= 37
                else "available"
            )
            db.add(
                Property(
                    code=code,
                    project_id=city.id,
                    property_type="apartment",
                    status=status,
                    area=area,
                    price=price,
                    floor=floor,
                    rooms=rooms,
                    section=f"Секция {index // 10 + 1}",
                    plan_url=plan_asset_url("apartment", rooms),
                    created_at=now - timedelta(days=80 - index),
                )
            )

        cottage = projects["Сосновый берег"]
        for index in range(15):
            code = f"СБ-{index + 1:02d}"
            property_type = "house" if index >= 9 else "land"
            existing_property = db.scalar(select(Property).where(Property.code == code))
            if existing_property:
                existing_property.plan_url = plan_asset_url(
                    existing_property.property_type,
                    existing_property.rooms,
                )
                continue
            area = Decimal(str(84 + index * 13 if property_type == "house" else 6 + (index % 5) * 1.5)).quantize(Decimal("0.01"))
            price = (
                8_900_000 + (index - 9) * 950_000
                if property_type == "house"
                else 1_850_000 + (index % 5) * 230_000
            )
            status = (
                "oral_hold" if index == 9
                else "paid_hold" if index in (10, 11)
                else "sold" if index >= 12
                else "available"
            )
            db.add(
                Property(
                    code=code,
                    project_id=cottage.id,
                    property_type=property_type,
                    status=status,
                    area=area,
                    price=price,
                    floor=None,
                    rooms=None,
                    section=f"Линия {index // 5 + 1}",
                    plan_url=plan_asset_url(property_type, None),
                    created_at=now - timedelta(days=55 - index),
                )
            )

        for property_obj in db.scalars(
            select(Property).where(Property.project_id.in_([city.id, cottage.id]))
        ).all():
            property_obj.plan_url = plan_asset_url(
                property_obj.property_type,
                property_obj.rooms,
            )
        db.flush()

        client_specs = [
            ("Ирина Лебедева", "1001"),
            ("Дмитрий Савельев", "1002"),
            ("Ольга Кузнецова", "1003"),
            ("Сергей Волков", "1004"),
            ("Анна Миронова", "1005"),
            ("Павел Смирнов", "1006"),
            ("Марина Фёдорова", "1007"),
            ("Артём Никитин", "1008"),
            ("Татьяна Белова", "1009"),
            ("Илья Громов", "1010"),
        ]
        clients: list[Client] = []
        for name, last4 in client_specs:
            key = fingerprint(name, last4)
            client = db.scalar(select(Client).where(Client.fingerprint == key))
            if not client:
                client = Client(
                    name=name,
                    normalized_name=" ".join(name.casefold().split()),
                    fingerprint=key,
                    phone_last4=last4,
                    phone_display=f"•••• {last4}",
                    created_at=now - timedelta(days=20 - len(clients)),
                )
                db.add(client)
                db.flush()
            clients.append(client)

        properties = db.scalars(select(Property).order_by(Property.id)).all()
        by_code = {prop.code: prop for prop in properties}
        hold_specs = [
            ("НК-04-01", clients[0], "oral", "demo-realtor", "Екатерина Петрова", now + timedelta(hours=41)),
            ("НК-04-02", clients[1], "oral", "demo-manager", "Мария Соколова", now + timedelta(hours=22)),
            ("НК-04-03", clients[2], "oral", "demo-realtor", "Екатерина Петрова", now + timedelta(hours=58)),
            ("НК-04-04", clients[3], "oral", "demo-manager", "Мария Соколова", now + timedelta(hours=65)),
            ("НК-04-05", clients[4], "paid", "demo-manager", "Мария Соколова", None),
            ("НК-04-06", clients[5], "paid", "demo-manager", "Мария Соколова", None),
            ("НК-04-07", clients[6], "paid", "demo-realtor", "Екатерина Петрова", None),
            ("СБ-10", clients[7], "oral", "demo-realtor", "Екатерина Петрова", now + timedelta(hours=30)),
            ("СБ-11", clients[8], "paid", "demo-manager", "Мария Соколова", None),
            ("СБ-12", clients[9], "paid", "demo-manager", "Мария Соколова", None),
        ]
        for code, client, kind, actor_id, actor_name, expiry in hold_specs:
            prop = by_code.get(code)
            if not prop:
                continue
            existing = db.scalar(
                select(Booking.id).where(
                    Booking.property_id == prop.id,
                    Booking.status == "active",
                    Booking.kind == kind,
                )
            )
            if existing:
                continue
            created_at = now - timedelta(hours=7)
            db.add(
                Booking(
                    property_id=prop.id,
                    client_id=client.id,
                    kind=kind,
                    status="active",
                    created_by_id=actor_id,
                    created_by_name=actor_name,
                    realtor_id="demo-realtor" if actor_id == "demo-realtor" else None,
                    realtor_name="Екатерина Петрова" if actor_id == "demo-realtor" else None,
                    created_at=created_at,
                    expires_at=expiry,
                )
            )

        fixation_specs = [
            (clients[0], now - timedelta(days=4)),
            (clients[2], now - timedelta(days=8)),
            (clients[7], now - timedelta(days=2)),
        ]
        for client, created_at in fixation_specs:
            if db.scalar(select(Fixation.id).where(Fixation.client_id == client.id, Fixation.active_fingerprint.is_not(None))):
                continue
            db.add(
                Fixation(
                    id=f"fix-{client.id:04d}",
                    client_id=client.id,
                    realtor_id="demo-realtor",
                    realtor_name="Екатерина Петрова",
                    agency="Агентство «Ключ»",
                    comment="Демо-фиксация клиента",
                    created_at=created_at,
                    expires_at=created_at + timedelta(days=30),
                    active_fingerprint=client.fingerprint,
                )
            )

        deal_specs = [
            (0, "НК-01-01", "lead", 2.5),
            (1, "НК-02-03", "showing", 2.5),
            (2, "НК-03-05", "oral_hold", 2.5),
            (3, "НК-01-07", "mortgage", 2.25),
            (4, "НК-02-08", "contract", 2.5),
            (5, "НК-03-09", "closed", 2.5),
            (6, "СБ-01", "showing", 3.0),
            (7, "СБ-02", "closed", 3.0),
        ]
        for index, code, stage, commission in deal_specs:
            prop = by_code.get(code)
            if not prop or db.scalar(select(Deal.id).where(Deal.property_id == prop.id, Deal.client_id == clients[index].id)):
                continue
            actor_id = "demo-realtor" if index % 3 != 0 else "demo-manager"
            actor_name = "Екатерина Петрова" if actor_id == "demo-realtor" else "Мария Соколова"
            created_at = now - timedelta(days=12 - index)
            deal = Deal(
                client_id=clients[index].id,
                property_id=prop.id,
                realtor_id=actor_id,
                realtor_name=actor_name,
                amount=prop.price,
                commission_percent=Decimal(str(commission)),
                stage=stage,
                created_at=created_at,
                updated_at=created_at + timedelta(days=2),
            )
            db.add(deal)
            db.flush()
            db.add(
                DealTimeline(
                    deal_id=deal.id,
                    action="Сделка создана",
                    subject=f"{stage} · {code}",
                    user_name=actor_name,
                    created_at=created_at,
                )
            )
            if stage == "closed":
                prop.status = "sold"

        for prop in properties[:8]:
            if not db.scalar(select(PriceHistory.id).where(PriceHistory.property_id == prop.id)):
                db.add(
                    PriceHistory(
                        property_id=prop.id,
                        price=round(prop.price * 0.96),
                        changed_at=now - timedelta(days=35),
                        changed_by="Александр Воронов",
                        reason="Стартовая цена",
                    )
                )
                db.add(
                    PriceHistory(
                        property_id=prop.id,
                        price=prop.price,
                        changed_at=now - timedelta(days=8),
                        changed_by="Мария Соколова",
                        reason="Обновление прайса",
                    )
                )

        if not db.scalar(select(Activity.id).limit(1)):
            activity_specs = [
                ("demo-realtor", "Екатерина Петрова", "Зафиксирован клиент", "Ирина Лебедева"),
                ("demo-manager", "Мария Соколова", "Создан показ", "Дмитрий Савельев · НК-01-01"),
                ("demo-manager", "Мария Соколова", "Оформлена устная бронь", "НК-04-02 · 72 часа"),
                ("demo-admin", "Александр Воронов", "Обновлён прайс", "Набережный квартал"),
                ("demo-realtor", "Екатерина Петрова", "Новая сделка", "НК-03-05"),
                ("demo-manager", "Мария Соколова", "Одобрена ипотека", "НК-01-07"),
            ]
            for index, (actor_id, actor_name, action, subject) in enumerate(activity_specs):
                db.add(
                    Activity(
                        actor_id=actor_id,
                        actor_name=actor_name,
                        action=action,
                        subject=subject,
                        created_at=now - timedelta(hours=index * 4 + 1),
                    )
                )

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
    print("CRM demo data seeded idempotently.")
