from __future__ import annotations

import html
import io
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import uuid4
from urllib.parse import urlsplit

import httpx
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from .db import Base, SessionLocal, engine, get_db
from .documents import booking_contract_pdf, property_offer_pdf
from .domain import (
    DEMO_USERS,
    add_activity,
    add_deal_timeline,
    client_fingerprint,
    current_user,
    decrypt_phone,
    effective_booking_expiry,
    expire_oral_bookings,
    get_or_create_client,
    require_role,
    serialize_booking,
    serialize_deal,
    serialize_property,
    utcnow,
)
from .media import plan_asset_url, static_media_file
from .models import (
    Activity,
    Asset,
    Booking,
    Client,
    Deal,
    Fixation,
    PriceHistory,
    Project,
    Property,
)
from .storage import (
    ALLOWED_MIME_TYPES,
    MAX_UPLOAD_BYTES,
    STATIC_DIR,
    UPLOAD_DIR,
    detect_image_mime,
    read_asset,
    safe_filename,
    store_asset,
)

logger = logging.getLogger("irtyshdev.crm")
crm = APIRouter()


class CachedMediaFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=604800, stale-while-revalidate=86400"
        return response


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DemoLoginInput(InputModel):
    role: Literal["admin", "manager", "realtor"]
    password: str = Field(min_length=1, max_length=120)


class CrmProjectInput(InputModel):
    name: str = Field(min_length=2, max_length=140)
    kind: Literal["residential", "cottage"]
    address: str = Field(min_length=4, max_length=240)
    description: str = Field(min_length=4, max_length=2000)


class CrmProjectUpdate(InputModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    address: str | None = Field(default=None, min_length=4, max_length=240)
    description: str | None = Field(default=None, min_length=4, max_length=2000)


class PropertyInput(InputModel):
    projectId: int
    type: Literal["apartment", "house", "land"]
    code: str = Field(min_length=1, max_length=40)
    area: float = Field(gt=0, le=10000)
    price: int = Field(gt=0)
    section: str = Field(min_length=1, max_length=60)
    floor: int | None = Field(default=None, ge=0)
    rooms: int | None = Field(default=None, ge=0, le=6)


class PropertyUpdate(InputModel):
    price: int | None = Field(default=None, gt=0)
    status: Literal["available", "sold"] | None = None
    area: float | None = Field(default=None, gt=0, le=10000)
    planUrl: str | None = Field(default=None, max_length=600)


class PriceIndexInput(InputModel):
    projectId: int
    percent: float = Field(ge=-50, le=100)
    onlyAvailable: bool = True


class PropertyPresentationInput(InputModel):
    propertyId: int
    mortgageProgram: Literal["family", "it", "standard"] = "family"
    downPayment: int | None = Field(default=None, ge=0)
    termYears: int = Field(default=20, ge=1, le=30)


class BookingContractInput(InputModel):
    bookingId: int


class BookingInput(InputModel):
    propertyId: int
    clientName: str = Field(min_length=2, max_length=120)
    kind: Literal["oral", "paid"]
    realtorId: str | None = None


class BookingActionInput(InputModel):
    action: Literal["extend", "convert_to_paid", "release"]


class FixationInput(InputModel):
    clientName: str = Field(min_length=2, max_length=120)
    phoneOrLast4: str = Field(min_length=4, max_length=24)
    comment: str | None = Field(default=None, max_length=1000)


class DealInput(InputModel):
    clientName: str = Field(min_length=2, max_length=120)
    propertyId: int
    amount: int = Field(gt=0)
    commissionPercent: float = Field(default=2.5, ge=0, le=100)
    stage: Literal["lead", "showing", "oral_hold", "mortgage", "contract", "closed"] = "lead"


class DealUpdate(InputModel):
    stage: Literal["lead", "showing", "oral_hold", "mortgage", "contract", "closed"] | None = None
    commissionPercent: float | None = Field(default=None, ge=0, le=100)
    commissionApproved: bool | None = None


class LeadInput(InputModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=7, max_length=30)
    projectId: int
    propertyId: int | None = None
    comment: str | None = Field(default=None, max_length=1000)


class PartnerLookupInput(InputModel):
    inn: str = Field(min_length=10, max_length=12)


def _project_response(db: Session, project: Project) -> dict[str, object]:
    properties = db.scalars(select(Property).where(Property.project_id == project.id)).all()
    return {
        "id": project.id,
        "name": project.name,
        "kind": project.kind,
        "address": project.address,
        "description": project.description,
        "totalProperties": len(properties),
        "availableProperties": sum(prop.status == "available" for prop in properties),
        "imageUrl": project.image_url,
    }


def _expire_fixations(db: Session) -> None:
    now = utcnow()
    expired = db.scalars(
        select(Fixation).where(
            Fixation.active_fingerprint.is_not(None),
            Fixation.expires_at <= now,
        )
    ).all()
    if expired:
        for fixation in expired:
            fixation.active_fingerprint = None
        db.commit()


def _fixation_response(fixation: Fixation, *, reveal_phone: bool) -> dict[str, object]:
    phone = decrypt_phone(fixation.client.phone_encrypted) if reveal_phone else None
    return {
        "id": fixation.id,
        "clientName": fixation.client.name,
        "phoneDisplay": phone or fixation.client.phone_display,
        "createdAt": fixation.created_at.isoformat(),
        "expiresAt": fixation.expires_at.isoformat(),
        "realtorName": fixation.realtor_name,
        "agency": fixation.agency,
    }


def _activity_response(event: Activity) -> dict[str, object]:
    return {
        "id": event.id,
        "action": event.action,
        "subject": event.subject,
        "createdAt": event.created_at.isoformat(),
        "userName": event.actor_name,
    }


def _iso_or_none(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


async def _telegram_notify(message: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.info("Telegram notifications are disabled; credentials are not configured.")
        return False
    try:
        async with httpx.AsyncClient(timeout=7) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": message, "disable_web_page_preview": True},
            )
            response.raise_for_status()
        return True
    except httpx.HTTPError as error:
        logger.warning("Telegram notification failed (%s).", type(error).__name__)
        return False


def _mortgage_values(
    program: str,
    price: int,
    down_payment: int | None,
    term_years: int = 20,
) -> tuple[float, int, int]:
    rates = {"family": 0.06, "it": 0.06, "standard": 0.18}
    rate = rates.get(program, 0.06)
    deposit = down_payment if down_payment is not None else round(price * 0.2)
    deposit = max(0, min(deposit, price))
    principal = max(0, price - deposit)
    monthly_rate = rate / 12
    months = max(1, min(term_years, 30)) * 12
    if principal == 0:
        payment = 0
    elif monthly_rate == 0:
        payment = round(principal / months)
    else:
        payment = round(principal * monthly_rate / (1 - (1 + monthly_rate) ** (-months)))
    return rate * 100, deposit, payment


def _plan_svg(property_obj: Property) -> str:
    rooms = property_obj.rooms or 1
    area = float(property_obj.area)
    area_unit = "сот." if property_obj.property_type == "land" else "м²"
    code = html.escape(property_obj.code)
    if property_obj.property_type == "land":
        body = (
            '<path d="M95 52h430v285H95z" fill="#E9F0E9" stroke="#1A5A46" stroke-width="5"/>'
            '<path d="M115 72h390v245H115z" fill="none" stroke="#BCA36C" stroke-width="3" stroke-dasharray="12 9"/>'
            '<path d="M145 95h165v95H145zM330 95h150v95H330z" fill="#fff" stroke="#1A5A46" stroke-width="4"/>'
        )
    elif property_obj.property_type == "house":
        body = (
            '<path d="M80 182 315 54l235 128v177H80z" fill="#F4EFE3" stroke="#1A5A46" stroke-width="6"/>'
            '<path d="M115 207h165v116H115zm185 0h210v116H300z" fill="#fff" stroke="#8FA39A" stroke-width="4"/>'
            '<path d="M202 207v116m110-59h180" stroke="#8FA39A" stroke-width="4"/>'
        )
    else:
        columns = min(max(rooms, 1), 4)
        parts = []
        for index in range(columns):
            x = 80 + index * (470 // columns)
            width = 470 // columns
            parts.append(
                f'<rect x="{x}" y="72" width="{width}" height="260" fill="#F4EFE3" stroke="#1A5A46" stroke-width="5"/>'
                f'<rect x="{x + 12}" y="84" width="{width - 24}" height="70" fill="#fff" stroke="#8FA39A" stroke-width="3"/>'
                f'<rect x="{x + 12}" y="166" width="{width - 24}" height="74" fill="#fff" stroke="#8FA39A" stroke-width="3"/>'
                f'<rect x="{x + 12}" y="252" width="{width - 24}" height="68" fill="#fff" stroke="#8FA39A" stroke-width="3"/>'
            )
        body = "".join(parts)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 620 410">'
        '<rect width="620" height="410" rx="24" fill="#F8FAFC"/>'
        f'<text x="40" y="38" font-family="Arial,sans-serif" font-size="18" fill="#53645E">{code} · {area:.1f} {area_unit}</text>'
        f"{body}"
        '<text x="40" y="385" font-family="Arial,sans-serif" font-size="13" fill="#64748B">Планировка показана для демонстрации</text>'
        '</svg>'
    )


def _pdf_filename(code: str, suffix: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", code).strip("-") or "object"
    return f"{suffix}-{slug}.pdf"


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    if os.environ.get("CRM_AUTO_SEED", "1").lower() not in {"0", "false", "no"}:
        from seed import seed

        seed()
    yield


app = FastAPI(
    title="IrtyshDev CRM API",
    version="1.0.0",
    description="API для каталога, шахматки, бронирований и CRM-возможностей девелопера в Омске.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=500)
session_secret = os.environ.get("SESSION_SECRET")
is_production = os.environ.get("CRM_ENV", "").lower() == "production"
if not session_secret:
    if is_production:
        raise RuntimeError("SESSION_SECRET must be set in production.")
    session_secret = "local-only-irtyshdev-crm-secret"
if is_production and not os.environ.get("DEMO_PASSWORD"):
    raise RuntimeError("DEMO_PASSWORD must be set in production.")
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret,
    session_cookie="irtyshdev_session",
    max_age=60 * 60 * 12,
    same_site="lax",
    https_only=is_production,
)


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    return JSONResponse(status_code=exc.status_code, content={"error": str(detail)})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    message = "Проверьте введённые данные."
    if errors:
        message = f"{message} {errors[0].get('msg', '')}"
    return JSONResponse(status_code=422, content={"error": message})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@crm.get("/auth/session")
def get_crm_session(request: Request) -> dict[str, object]:
    user = request.session.get("user")
    if not isinstance(user, dict):
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": user}


@crm.post("/auth/demo-login")
def login_crm_demo(body: DemoLoginInput, request: Request) -> dict[str, object]:
    expected = os.environ.get("DEMO_PASSWORD", "DemoOmsk2026!")
    if not secrets.compare_digest(body.password, expected):
        raise HTTPException(status_code=401, detail="Неверный демо-пароль.")
    user = DEMO_USERS[body.role].copy()
    request.session["user"] = user
    return {"authenticated": True, "user": user}


@crm.post("/auth/logout")
def logout_crm(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"ok": True}


@crm.get("/projects")
def get_crm_projects(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    projects = db.scalars(select(Project).order_by(Project.id)).all()
    return [_project_response(db, project) for project in projects]


@crm.post("/projects", status_code=201)
def create_crm_project(
    body: CrmProjectInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin")
    if db.scalar(select(Project.id).where(Project.name == body.name.strip())):
        raise HTTPException(status_code=409, detail="Проект с таким названием уже есть.")
    project = Project(
        name=body.name.strip(),
        kind=body.kind,
        address=body.address.strip(),
        description=body.description.strip(),
        image_url=None,
        created_at=utcnow(),
    )
    db.add(project)
    db.flush()
    add_activity(db, user, "Создан проект", project.name)
    db.commit()
    db.refresh(project)
    return _project_response(db, project)


@crm.patch("/projects/{project_id}")
def update_crm_project(
    project_id: int,
    body: CrmProjectUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin")
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes and db.scalar(select(Project.id).where(Project.name == changes["name"], Project.id != project.id)):
        raise HTTPException(status_code=409, detail="Проект с таким названием уже есть.")
    for field, value in changes.items():
        setattr(project, {"name": "name", "address": "address", "description": "description"}[field], value.strip())
    add_activity(db, user, "Обновлён проект", project.name)
    db.commit()
    db.refresh(project)
    return _project_response(db, project)


@crm.get("/properties")
def get_crm_properties(
    projectId: int | None = None,
    propertyType: Literal["apartment", "house", "land"] | None = None,
    status: Literal["available", "oral_hold", "paid_hold", "sold"] | None = None,
    rooms: int | None = None,
    minArea: float | None = None,
    maxArea: float | None = None,
    minPrice: int | None = None,
    maxPrice: int | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    expire_oral_bookings(db)
    query = select(Property).options(joinedload(Property.project)).order_by(
        Property.project_id, Property.section, Property.floor, Property.code
    )
    if projectId is not None:
        query = query.where(Property.project_id == projectId)
    if propertyType:
        query = query.where(Property.property_type == propertyType)
    if status:
        query = query.where(Property.status == status)
    if rooms is not None:
        query = query.where(Property.rooms == rooms)
    if minArea is not None:
        query = query.where(Property.area >= minArea)
    if maxArea is not None:
        query = query.where(Property.area <= maxArea)
    if minPrice is not None:
        query = query.where(Property.price >= minPrice)
    if maxPrice is not None:
        query = query.where(Property.price <= maxPrice)
    properties = db.scalars(query).all()
    properties.sort(key=lambda item: (item.project_id, tuple(
        (1, int(part)) if part.isdigit() else (0, part.casefold())
        for part in re.split(r"(\d+)", item.code)
    )))
    return [serialize_property(db, property_obj) for property_obj in properties]


@crm.post("/properties", status_code=201)
def create_crm_property(
    body: PropertyInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin")
    project = db.get(Project, body.projectId)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден.")
    if db.scalar(select(Property.id).where(Property.code == body.code.strip())):
        raise HTTPException(status_code=409, detail="Объект с таким номером уже существует.")
    prop = Property(
        code=body.code.strip(),
        project_id=project.id,
        property_type=body.type,
        status="available",
        area=Decimal(str(body.area)),
        price=body.price,
        floor=body.floor,
        rooms=body.rooms,
        section=body.section.strip(),
        plan_url=None,
        created_at=utcnow(),
    )
    db.add(prop)
    db.flush()
    db.add(PriceHistory(property_id=prop.id, price=prop.price, changed_at=utcnow(), changed_by=user["name"], reason="Стартовая цена"))
    add_activity(db, user, "Добавлен объект", prop.code)
    db.commit()
    db.refresh(prop)
    return serialize_property(db, prop)


@crm.get("/properties/{property_id}")
def get_crm_property(
    property_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    expire_oral_bookings(db)
    property_obj = db.scalar(
        select(Property)
        .options(joinedload(Property.project), selectinload(Property.price_history))
        .where(Property.id == property_id)
    )
    if not property_obj:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    user = request.session.get("user")
    return serialize_property(db, property_obj, user if isinstance(user, dict) else None, detail=True)


@crm.patch("/properties/{property_id}")
def update_crm_property(
    property_id: int,
    body: PropertyUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin")
    property_obj = db.get(Property, property_id)
    if not property_obj:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is not None:
        active = db.scalar(
            select(Booking.id).where(Booking.property_id == property_id, Booking.status == "active").limit(1)
        )
        if active:
            raise HTTPException(status_code=409, detail="Сначала завершите активную бронь объекта.")
        property_obj.status = changes["status"]
    if "price" in changes and changes["price"] is not None and changes["price"] != property_obj.price:
        property_obj.price = changes["price"]
        db.add(
            PriceHistory(
                property_id=property_obj.id,
                price=property_obj.price,
                changed_at=utcnow(),
                changed_by=user["name"],
                reason="Ручное изменение цены",
            )
        )
    if "area" in changes and changes["area"] is not None:
        property_obj.area = Decimal(str(changes["area"]))
    if "planUrl" in changes:
        property_obj.plan_url = changes["planUrl"]
    add_activity(db, user, "Обновлён объект", property_obj.code)
    db.commit()
    db.refresh(property_obj)
    return serialize_property(db, property_obj)


@crm.post("/properties/bulk-index")
def bulk_index_prices(
    body: PriceIndexInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    user = current_user(request)
    require_role(user, "admin")
    project = db.get(Project, body.projectId)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден.")
    query = select(Property).where(Property.project_id == body.projectId)
    if body.onlyAvailable:
        query = query.where(Property.status == "available")
    properties = db.scalars(query).all()
    changes: list[int] = []
    for prop in properties:
        old_price = prop.price
        new_price = max(1, round(old_price * (1 + body.percent / 100)))
        if new_price == old_price:
            continue
        prop.price = new_price
        change = new_price - old_price
        changes.append(change)
        db.add(
            PriceHistory(
                property_id=prop.id,
                price=new_price,
                changed_at=utcnow(),
                changed_by=user["name"],
                reason=f"Индексация {body.percent:+g}%",
            )
        )
    add_activity(db, user, "Проведена индексация цен", f"{project.name} · {len(changes)} объектов")
    db.commit()
    return {
        "updatedCount": len(changes),
        "averageChange": round(sum(changes) / len(changes)) if changes else 0,
    }


@crm.post("/presentations/property.pdf")
def create_property_presentation(
    body: PropertyPresentationInput,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    prop = db.scalar(select(Property).options(joinedload(Property.project)).where(Property.id == body.propertyId))
    if not prop:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    rate, deposit, monthly = _mortgage_values(
        body.mortgageProgram,
        prop.price,
        body.downPayment,
        body.termYears,
    )
    pdf = property_offer_pdf(
        project_name=prop.project.name,
        project_address=prop.project.address,
        code=prop.code,
        property_type=prop.property_type,
        area=float(prop.area),
        rooms=prop.rooms,
        floor=prop.floor,
        price=prop.price,
        mortgage_program=body.mortgageProgram,
        annual_rate=rate,
        down_payment=deposit,
        monthly_payment=monthly,
        term_years=body.termYears,
        project_image_path=static_media_file(prop.project.image_url),
        plan_image_path=(
            static_media_file(prop.plan_url)
            or static_media_file(plan_asset_url(prop.property_type, prop.rooms))
        ),
    )
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{_pdf_filename(prop.code, "offer")}"'},
    )


@crm.get("/properties/{property_id}/plan.svg")
def get_property_plan(property_id: int, db: Session = Depends(get_db)) -> Response:
    property_obj = db.get(Property, property_id)
    if not property_obj:
        raise HTTPException(status_code=404, detail="Планировка не найдена.")
    return Response(
        content=_plan_svg(property_obj),
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


@crm.get("/bookings")
def get_crm_bookings(request: Request, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = current_user(request)
    expire_oral_bookings(db)
    query = select(Booking).options(joinedload(Booking.client), joinedload(Booking.property)).order_by(Booking.created_at.desc())
    if user["role"] == "realtor":
        query = query.where(Booking.realtor_id == user["id"])
    bookings = db.scalars(query.limit(100)).all()
    return [serialize_booking(booking, user, booking.property) for booking in bookings]


@crm.post("/bookings", status_code=201)
def create_crm_booking(
    body: BookingInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    if user["role"] == "realtor" and body.kind != "oral":
        raise HTTPException(status_code=403, detail="Партнёр может создать только устную бронь.")
    expire_oral_bookings(db)
    property_obj = db.get(Property, body.propertyId)
    if not property_obj:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    if property_obj.status != "available":
        raise HTTPException(status_code=409, detail="Объект уже недоступен для бронирования.")
    client = get_or_create_client(db, body.clientName)
    realtor_id: str | None = None
    realtor_name: str | None = None
    if user["role"] == "realtor":
        realtor_id, realtor_name = user["id"], user["name"]
    elif body.realtorId:
        if body.realtorId != DEMO_USERS["realtor"]["id"]:
            raise HTTPException(status_code=400, detail="Неизвестный риелтор.")
        realtor_id, realtor_name = DEMO_USERS["realtor"]["id"], DEMO_USERS["realtor"]["name"]
    now = utcnow()
    booking = Booking(
        property_id=property_obj.id,
        client_id=client.id,
        kind=body.kind,
        status="active",
        created_by_id=user["id"],
        created_by_name=user["name"],
        realtor_id=realtor_id,
        realtor_name=realtor_name,
        created_at=now,
        expires_at=now + (timedelta(hours=72) if body.kind == "oral" else timedelta(days=14)),
    )
    property_obj.status = "oral_hold" if body.kind == "oral" else "paid_hold"
    db.add(booking)
    db.flush()
    add_activity(db, user, "Создана бронь", f"{property_obj.code} · {client.name}")
    db.commit()
    db.refresh(booking)
    return serialize_booking(booking, user, property_obj)


@crm.patch("/bookings/{booking_id}")
def update_crm_booking(
    booking_id: int,
    body: BookingActionInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin", "manager")
    expire_oral_bookings(db)
    booking = db.scalar(
        select(Booking)
        .options(joinedload(Booking.property), joinedload(Booking.client))
        .where(Booking.id == booking_id)
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Бронь не найдена.")
    if booking.status != "active":
        raise HTTPException(status_code=409, detail="Эта бронь уже завершена.")
    if body.action == "extend":
        if booking.kind != "oral":
            raise HTTPException(status_code=409, detail="Продлить можно только устную бронь.")
        booking.expires_at = utcnow() + timedelta(hours=72)
    elif body.action == "convert_to_paid":
        booking.kind = "paid"
        booking.expires_at = utcnow() + timedelta(days=14)
        booking.property.status = "paid_hold"
    else:
        booking.status = "released"
        booking.expires_at = None
        booking.property.status = "available"
    add_activity(db, user, "Обновлена бронь", f"{booking.property.code} · {body.action}")
    db.commit()
    db.refresh(booking)
    return serialize_booking(booking, user, booking.property)


@crm.post("/documents/booking-contract")
def create_booking_contract(
    body: BookingContractInput,
    request: Request,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    user = current_user(request)
    require_role(user, "admin", "manager", "realtor")
    expire_oral_bookings(db)
    booking = db.scalar(
        select(Booking)
        .options(
            joinedload(Booking.client),
            joinedload(Booking.property).joinedload(Property.project),
        )
        .where(Booking.id == body.bookingId)
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Бронь не найдена.")
    if user["role"] == "realtor" and booking.realtor_id != user["id"]:
        raise HTTPException(status_code=403, detail="Можно скачать договор только по своей брони.")
    prop = booking.property
    pdf = booking_contract_pdf(
        project_name=prop.project.name,
        project_address=prop.project.address,
        code=prop.code,
        client_name=booking.client.name,
        property_type=prop.property_type,
        area=float(prop.area),
        price=prop.price,
        booking_kind=booking.kind,
        created_at=booking.created_at.strftime("%d.%m.%Y %H:%M"),
        expires_at=(
            effective_booking_expiry(booking).strftime("%d.%m.%Y %H:%M")
            if effective_booking_expiry(booking)
            else None
        ),
    )
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{_pdf_filename(prop.code, "booking")}"'},
    )


@crm.get("/clients")
def get_crm_clients(request: Request, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = current_user(request)
    _expire_fixations(db)
    now = utcnow()
    if user["role"] == "realtor":
        fixations = db.scalars(
            select(Fixation)
            .options(joinedload(Fixation.client))
            .where(Fixation.realtor_id == user["id"], Fixation.expires_at > now)
            .order_by(Fixation.created_at.desc())
        ).all()
        pairs = [(fix.client, fix) for fix in fixations]
    else:
        clients = db.scalars(select(Client).order_by(Client.created_at.desc()).limit(250)).all()
        pairs = []
        for client in clients:
            fixation = db.scalar(
                select(Fixation)
                .where(Fixation.client_id == client.id, Fixation.expires_at > now)
                .order_by(Fixation.created_at.desc())
                .limit(1)
            )
            pairs.append((client, fixation))
    result = []
    seen: set[int] = set()
    for client, fixation in pairs:
        if client.id in seen:
            continue
        seen.add(client.id)
        reveal_phone = user["role"] in {"admin", "manager"} or (fixation and fixation.realtor_id == user["id"])
        phone = decrypt_phone(client.phone_encrypted) if reveal_phone else None
        result.append(
            {
                "id": client.id,
                "name": client.name,
                "phoneDisplay": phone or client.phone_display,
                "fixationUntil": _iso_or_none(fixation.expires_at) if fixation else None,
                "ownerName": fixation.realtor_name if fixation else "Без фиксации",
                "ownerRole": "realtor" if fixation else "manager",
            }
        )
    return result


@crm.get("/fixations")
def get_crm_fixations(request: Request, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = current_user(request)
    _expire_fixations(db)
    query = select(Fixation).options(joinedload(Fixation.client)).where(Fixation.expires_at > utcnow())
    if user["role"] == "realtor":
        query = query.where(Fixation.realtor_id == user["id"])
    fixations = db.scalars(query.order_by(Fixation.created_at.desc()).limit(100)).all()
    return [
        _fixation_response(fixation, reveal_phone=(user["role"] in {"admin", "manager"} or fixation.realtor_id == user["id"]))
        for fixation in fixations
    ]


@crm.post("/fixations/check")
def check_client_fixation(
    body: FixationInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    _expire_fixations(db)
    last4 = re.sub(r"\D", "", body.phoneOrLast4)[-4:]
    fingerprint = client_fingerprint(body.clientName, last4)
    fixation = db.scalar(
        select(Fixation)
        .options(joinedload(Fixation.client))
        .where(Fixation.active_fingerprint == fingerprint, Fixation.expires_at > utcnow())
        .limit(1)
    )
    if not fixation:
        return {"available": True, "matchDate": None, "ownerType": None}
    own = fixation.realtor_id == user["id"]
    return {
        "available": own,
        "matchDate": fixation.created_at.isoformat(),
        "ownerType": "realtor",
    }


@crm.post("/fixations", status_code=201, response_model=None)
async def create_client_fixation(
    body: FixationInput,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse | dict[str, object]:
    user = current_user(request)
    require_role(user, "realtor")
    _expire_fixations(db)
    client = get_or_create_client(db, body.clientName, body.phoneOrLast4)
    active = db.scalar(
        select(Fixation)
        .options(joinedload(Fixation.client))
        .where(Fixation.active_fingerprint == client.fingerprint, Fixation.expires_at > utcnow())
        .limit(1)
    )
    if active:
        if active.realtor_id == user["id"]:
            return _fixation_response(active, reveal_phone=True)
        return JSONResponse(
            status_code=409,
            content={
                "error": "Клиент уже закреплён за другим участником.",
                "matchDate": active.created_at.isoformat(),
                "ownerType": "realtor",
            },
        )
    now = utcnow()
    fixation = Fixation(
        id=str(uuid4()),
        client_id=client.id,
        realtor_id=user["id"],
        realtor_name=user["name"],
        agency=user["agency"],
        comment=body.comment,
        created_at=now,
        expires_at=now + timedelta(days=30),
        active_fingerprint=client.fingerprint,
    )
    db.add(fixation)
    add_activity(db, user, "Зафиксирован клиент", client.name)
    try:
        db.commit()
    except Exception:
        db.rollback()
        active = db.scalar(
            select(Fixation)
            .options(joinedload(Fixation.client))
            .where(Fixation.active_fingerprint == client.fingerprint, Fixation.expires_at > utcnow())
            .limit(1)
        )
        if active:
            return JSONResponse(
                status_code=409,
                content={
                    "error": "Клиент уже закреплён за другим участником.",
                    "matchDate": active.created_at.isoformat(),
                    "ownerType": "realtor",
                },
            )
        raise
    db.refresh(fixation)
    await _telegram_notify(f"Новая фиксация клиента: {client.name}, агентство {user['agency']}.")
    return _fixation_response(fixation, reveal_phone=True)


@crm.get("/deals")
def get_crm_deals(request: Request, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = current_user(request)
    query = (
        select(Deal)
        .options(
            joinedload(Deal.client),
            joinedload(Deal.property),
            selectinload(Deal.timeline),
        )
        .order_by(Deal.updated_at.desc())
    )
    if user["role"] == "realtor":
        query = query.where(Deal.realtor_id == user["id"])
    deals = db.scalars(query.limit(150)).all()
    return [serialize_deal(deal) for deal in deals]


@crm.post("/deals", status_code=201)
def create_crm_deal(
    body: DealInput,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    property_obj = db.get(Property, body.propertyId)
    if not property_obj:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    if property_obj.status == "sold":
        raise HTTPException(status_code=409, detail="Нельзя создать сделку по проданному объекту.")
    client = get_or_create_client(db, body.clientName)
    now = utcnow()
    deal = Deal(
        client_id=client.id,
        property_id=property_obj.id,
        realtor_id=user["id"],
        realtor_name=user["name"],
        amount=body.amount,
        commission_percent=Decimal(str(body.commissionPercent)),
        commission_approved=False,
        stage=body.stage,
        created_at=now,
        updated_at=now,
    )
    db.add(deal)
    db.flush()
    add_deal_timeline(db, deal, user, "Создана сделка", body.stage)
    add_activity(db, user, "Создана сделка", f"{client.name} · {property_obj.code}")
    db.commit()
    deal = db.scalar(
        select(Deal)
        .options(joinedload(Deal.client), joinedload(Deal.property), selectinload(Deal.timeline))
        .where(Deal.id == deal.id)
    )
    return serialize_deal(deal)


@crm.patch("/deals/{deal_id}")
def update_crm_deal(
    deal_id: int,
    body: DealUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    deal = db.scalar(
        select(Deal)
        .options(joinedload(Deal.client), joinedload(Deal.property), selectinload(Deal.timeline))
        .where(Deal.id == deal_id)
    )
    if not deal:
        raise HTTPException(status_code=404, detail="Сделка не найдена.")
    if user["role"] == "realtor" and deal.realtor_id != user["id"]:
        raise HTTPException(status_code=403, detail="Можно менять только свои сделки.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "commissionPercent" in changes and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Размер комиссии может менять только руководитель.")
    if "commissionApproved" in changes and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Подтверждать комиссию может только руководитель.")
    if "stage" in changes:
        stage_order = ["lead", "showing", "oral_hold", "mortgage", "contract", "closed"]
        new_stage = changes["stage"]
        if user["role"] == "realtor" and abs(stage_order.index(new_stage) - stage_order.index(deal.stage)) > 1:
            raise HTTPException(status_code=409, detail="Риелтор может переводить сделку только на соседний этап.")
        if deal.stage == "closed" and new_stage != "closed":
            raise HTTPException(status_code=409, detail="Закрытую сделку нельзя вернуть на предыдущий этап.")
        old_stage = deal.stage
        deal.stage = new_stage
        if old_stage != new_stage:
            add_deal_timeline(db, deal, user, "Изменён этап сделки", f"{old_stage} → {new_stage}")
        if new_stage == "closed":
            deal.property.status = "sold"
            active_bookings = db.scalars(
                select(Booking).where(Booking.property_id == deal.property_id, Booking.status == "active")
            ).all()
            for booking in active_bookings:
                booking.status = "converted"
                booking.expires_at = None
    if "commissionPercent" in changes:
        deal.commission_percent = Decimal(str(changes["commissionPercent"]))
        deal.commission_approved = False
        add_deal_timeline(db, deal, user, "Изменена комиссия", f"{deal.commission_percent}%")
    if "commissionApproved" in changes:
        deal.commission_approved = changes["commissionApproved"]
        add_deal_timeline(
            db,
            deal,
            user,
            "Комиссия подтверждена" if deal.commission_approved else "Подтверждение комиссии отменено",
            f"{deal.commission_percent}%",
        )
    deal.updated_at = utcnow()
    add_activity(db, user, "Обновлена сделка", f"{deal.client.name} · {deal.property.code}")
    db.commit()
    deal = db.scalar(
        select(Deal)
        .options(joinedload(Deal.client), joinedload(Deal.property), selectinload(Deal.timeline))
        .where(Deal.id == deal.id)
    )
    return serialize_deal(deal)


@crm.post("/leads", status_code=201)
async def create_crm_lead(
    body: LeadInput,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    project = db.get(Project, body.projectId)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден.")
    property_obj = db.get(Property, body.propertyId) if body.propertyId else None
    if body.propertyId and not property_obj:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    if property_obj and property_obj.project_id != project.id:
        raise HTTPException(status_code=400, detail="Объект не относится к выбранному проекту.")
    client = get_or_create_client(db, body.name, body.phone)
    if not property_obj:
        property_obj = db.scalar(
            select(Property)
            .where(Property.project_id == project.id, Property.status == "available")
            .order_by(Property.price)
            .limit(1)
        )
    if property_obj:
        user = DEMO_USERS["manager"]
        now = utcnow()
        deal = Deal(
            client_id=client.id,
            property_id=property_obj.id,
            realtor_id=user["id"],
            realtor_name=user["name"],
            amount=property_obj.price,
            commission_percent=Decimal("0"),
            commission_approved=False,
            stage="lead",
            created_at=now,
            updated_at=now,
        )
        db.add(deal)
        db.flush()
        add_deal_timeline(db, deal, user, "Заявка с каталога", body.comment or project.name)
        add_activity(db, user, "Новая заявка с витрины", f"{client.name} · {project.name}")
    db.commit()
    await _telegram_notify(
        f"Новая заявка с каталога «{project.name}»: {client.name}, телефон заканчивается на {client.phone_last4}."
    )
    return {"ok": True}


@crm.get("/dashboard/summary")
def get_crm_dashboard_summary(request: Request, db: Session = Depends(get_db)) -> dict[str, object]:
    user = current_user(request)
    expire_oral_bookings(db)
    _expire_fixations(db)
    now = utcnow()
    properties = db.scalars(select(Property)).all()
    active_deals_query = select(Deal).where(Deal.stage != "closed")
    if user["role"] == "realtor":
        active_deals_query = active_deals_query.where(Deal.realtor_id == user["id"])
    active_deals = db.scalars(active_deals_query).all()
    active_bookings_query = select(Booking).where(Booking.status == "active")
    if user["role"] == "realtor":
        active_bookings_query = active_bookings_query.where(Booking.realtor_id == user["id"])
    active_bookings = db.scalars(active_bookings_query).all()
    recent_query = select(Activity).order_by(Activity.created_at.desc())
    if user["role"] == "realtor":
        recent_query = recent_query.where(Activity.actor_id == user["id"])
    recent = db.scalars(recent_query.limit(8)).all()
    pipeline_value = sum(deal.amount for deal in active_deals)
    oral = sum(prop.status == "oral_hold" for prop in properties)
    paid = sum(prop.status == "paid_hold" for prop in properties)
    sold = sum(prop.status == "sold" for prop in properties)
    available = sum(prop.status == "available" for prop in properties)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sold_this_month = db.scalar(
        select(func.count(Deal.id)).where(Deal.stage == "closed", Deal.updated_at >= month_start)
    ) or 0
    reserved_this_month = db.scalar(
        select(func.count(Booking.id)).where(Booking.created_at >= month_start, Booking.status.in_(["active", "converted"]))
    ) or 0
    expiring_soon = sum(
        bool(booking.expires_at and booking.expires_at <= now + timedelta(hours=24))
        for booking in active_bookings
    )
    progressed = db.scalar(
        select(func.count(Deal.id)).where(Deal.stage.in_(["oral_hold", "mortgage", "contract", "closed"]))
    ) or 0
    showing_total = db.scalar(
        select(func.count(Deal.id)).where(Deal.stage.in_(["showing", "oral_hold", "mortgage", "contract", "closed"]))
    ) or 0
    return {
        "inventory": {
            "total": len(properties),
            "available": available,
            "oralHold": oral,
            "paidHold": paid,
            "sold": sold,
            "remainingValue": sum(prop.price for prop in properties if prop.status != "sold"),
        },
        "bookings": {"active": len(active_bookings), "expiringSoon": expiring_soon},
        "pipeline": {
            "activeDeals": len(active_deals),
            "value": pipeline_value,
            "conversion": round(progressed / showing_total * 100, 1) if showing_total else 0,
        },
        "monthly": {"sold": int(sold_this_month), "reserved": int(reserved_this_month)},
        "recentActivities": [_activity_response(item) for item in recent],
    }


def _analytics_period_start(now: datetime, period: Literal["month", "quarter", "year"]) -> datetime:
    if period == "year":
        return now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "quarter":
        quarter_start_month = ((now.month - 1) // 3) * 3 + 1
        return now.replace(month=quarter_start_month, day=1, hour=0, minute=0, second=0, microsecond=0)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@crm.get("/analytics")
def get_crm_analytics(
    request: Request,
    period: Literal["month", "quarter", "year"] = "month",
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin", "manager")
    now = utcnow()
    period_start = _analytics_period_start(now, period)
    properties = db.scalars(select(Property).options(joinedload(Property.project))).all()
    all_deals = db.scalars(
        select(Deal).options(joinedload(Deal.property).joinedload(Property.project))
    ).all()
    closed_in_period = [
        deal for deal in all_deals
        if deal.stage == "closed" and deal.updated_at >= period_start
    ]
    deals_in_period = [deal for deal in all_deals if deal.created_at >= period_start]
    active_bookings = db.scalars(
        select(Booking).options(joinedload(Booking.property)).where(Booking.status == "active")
    ).all()
    reserved_properties = {booking.property_id: booking.property for booking in active_bookings}
    reserved_value = sum(prop.price for prop in reserved_properties.values())
    remaining_value = sum(prop.price for prop in properties if prop.status != "sold")
    residential_inventory = [
        prop for prop in properties
        if prop.property_type in {"apartment", "house"} and prop.status != "sold"
    ]
    residential_area = sum(float(prop.area) for prop in residential_inventory)
    average_price_per_sqm = (
        round(sum(prop.price for prop in residential_inventory) / residential_area)
        if residential_area else 0
    )

    internal_user_ids = {
        DEMO_USERS["admin"]["id"],
        DEMO_USERS["manager"]["id"],
    }
    profile_by_id = {profile["id"]: profile for profile in DEMO_USERS.values()}
    fixations = db.scalars(select(Fixation).order_by(Fixation.created_at.asc())).all()
    latest_partner_fixation: dict[str, Fixation] = {}
    for fixation in fixations:
        if fixation.realtor_id not in internal_user_ids:
            latest_partner_fixation[fixation.realtor_id] = fixation

    partner_rows: dict[tuple[str, str], dict[str, object]] = {}

    def partner_row(realtor_id: str, realtor_name: str, agency: str | None = None) -> dict[str, object]:
        profile = profile_by_id.get(realtor_id, {})
        latest_fixation = latest_partner_fixation.get(realtor_id)
        agency_name = agency or (
            latest_fixation.agency if latest_fixation else profile.get("agency")
        ) or "Партнёрское агентство"
        display_name = realtor_name or (
            latest_fixation.realtor_name if latest_fixation else profile.get("name")
        ) or "Риелтор"
        key = (str(agency_name), str(display_name))
        return partner_rows.setdefault(
            key,
            {
                "agency": key[0],
                "realtorName": key[1],
                "fixations": 0,
                "closedDeals": 0,
                "commission": 0,
            },
        )

    for fixation in fixations:
        if fixation.created_at >= period_start and fixation.realtor_id not in internal_user_ids:
            row = partner_row(fixation.realtor_id, fixation.realtor_name, fixation.agency)
            row["fixations"] = int(row["fixations"]) + 1

    total_revenue = sum(deal.amount for deal in closed_in_period)
    partner_revenue = 0
    pending_commissions = 0
    pending_commission_count = 0
    project_sales: dict[int, dict[str, int]] = {}
    for deal in closed_in_period:
        sale = project_sales.setdefault(deal.property.project_id, {"count": 0, "amount": 0})
        sale["count"] += 1
        sale["amount"] += deal.amount
        commission = round(deal.amount * float(deal.commission_percent) / 100)
        if not deal.commission_approved:
            pending_commissions += commission
            pending_commission_count += 1
        if deal.realtor_id not in internal_user_ids:
            partner_revenue += deal.amount
            row = partner_row(deal.realtor_id, deal.realtor_name)
            row["closedDeals"] = int(row["closedDeals"]) + 1
            row["commission"] = int(row["commission"]) + commission

    stage_order = ["lead", "showing", "oral_hold", "mortgage", "contract", "closed"]
    stage_labels = {
        "lead": "Обращение / фиксация",
        "showing": "Показ на объекте",
        "oral_hold": "Устная бронь",
        "mortgage": "Одобрение ипотеки",
        "contract": "Подготовка договора",
        "closed": "Сделка закрыта",
    }
    stage_indexes = {stage: index for index, stage in enumerate(stage_order)}
    deal_stages: list[dict[str, object]] = []
    previous_reached: int | None = None
    for index, stage in enumerate(stage_order):
        reached = sum(stage_indexes.get(deal.stage, 0) >= index for deal in deals_in_period)
        conversion = (
            round(reached / previous_reached * 100, 1)
            if previous_reached else None
        )
        deal_stages.append({
            "stage": stage,
            "label": stage_labels[stage],
            "deals": reached,
            "conversionFromPrevious": conversion,
        })
        previous_reached = reached
    showing_reached = int(deal_stages[1]["deals"])
    booking_reached = int(deal_stages[2]["deals"])
    showing_to_booking = round(booking_reached / showing_reached * 100, 1) if showing_reached else 0

    projects = db.scalars(select(Project).options(selectinload(Project.properties)).order_by(Project.name)).all()
    project_rows: list[dict[str, object]] = []
    for project in projects:
        project_properties = project.properties
        sales = project_sales.get(project.id, {"count": 0, "amount": 0})
        project_rows.append({
            "name": project.name,
            "totalProperties": len(project_properties),
            "available": sum(prop.status == "available" for prop in project_properties),
            "reserved": sum(prop.status in {"oral_hold", "paid_hold"} for prop in project_properties),
            "sold": sum(prop.status == "sold" for prop in project_properties),
            "remainingValue": sum(prop.price for prop in project_properties if prop.status != "sold"),
            "closedDeals": sales["count"],
            "salesValue": sales["amount"],
        })

    partners = sorted(
        partner_rows.values(),
        key=lambda row: (
            int(row["commission"]),
            int(row["closedDeals"]),
            int(row["fixations"]),
        ),
        reverse=True,
    )
    agency_totals: dict[str, dict[str, object]] = {}
    for row in partners:
        agency = str(row["agency"])
        total = agency_totals.setdefault(agency, {"name": agency, "deals": 0, "commission": 0})
        total["deals"] = int(total["deals"]) + int(row["closedDeals"])
        total["commission"] = int(total["commission"]) + int(row["commission"])
    agencies = sorted(
        agency_totals.values(),
        key=lambda row: int(row["commission"]),
        reverse=True,
    )
    revenue = total_revenue
    return {
        "remainingValue": remaining_value,
        "reservedValue": reserved_value,
        "soldThisMonth": revenue,
        "showingToBookingConversion": showing_to_booking,
        "pendingCommissions": pending_commissions,
        "agencies": agencies,
        "period": period,
        "revenue": revenue,
        "closedDealsCount": len(closed_in_period),
        "activeBookingsCount": len(active_bookings),
        "averagePricePerSqm": average_price_per_sqm,
        "partnerSalesShare": round(partner_revenue / revenue * 100, 1) if revenue else 0,
        "pendingCommissionCount": pending_commission_count,
        "partners": partners,
        "dealStages": deal_stages,
        "projects": project_rows,
    }


@crm.get("/activities")
def get_crm_activities(
    request: Request,
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    user = current_user(request)
    query = select(Activity).order_by(Activity.created_at.desc())
    if user["role"] == "realtor":
        query = query.where(Activity.actor_id == user["id"])
    events = db.scalars(query.limit(60)).all()
    return [_activity_response(event) for event in events]


@crm.post("/uploads", status_code=201)
async def upload_crm_asset(
    request: Request,
    propertyId: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    user = current_user(request)
    require_role(user, "admin", "manager")
    prop = db.get(Property, propertyId)
    if not prop:
        raise HTTPException(status_code=404, detail="Объект не найден.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Файл превышает ограничение 8 МБ.")
    detected = detect_image_mime(content)
    if detected not in ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=400, detail="Разрешены только JPG, PNG и WebP.")
    if file.content_type not in {detected, "application/octet-stream", None}:
        raise HTTPException(status_code=400, detail="Тип файла не совпадает с его содержимым.")
    asset_id = str(uuid4())
    file_name = safe_filename(file.filename)
    try:
        object_path, storage_type, storage_key = store_asset(asset_id, file_name, detected, content)
    except Exception as error:
        logger.error("Asset storage failed (%s).", type(error).__name__)
        raise HTTPException(status_code=503, detail="Не удалось сохранить файл. Проверьте настройки хранилища.") from error
    asset = Asset(
        id=asset_id,
        property_id=prop.id,
        file_name=file_name,
        object_path=object_path,
        mime_type=detected,
        size=len(content),
        storage_type=storage_type,
        storage_key=storage_key,
        created_at=utcnow(),
    )
    db.add(asset)
    prop.plan_url = object_path
    add_activity(db, user, "Загружен материал объекта", f"{prop.code} · {file_name}")
    db.commit()
    return {
        "id": asset.id,
        "propertyId": asset.property_id,
        "fileName": asset.file_name,
        "objectPath": asset.object_path,
        "mimeType": asset.mime_type,
        "size": asset.size,
    }


@crm.get("/uploads/{asset_id}")
def get_crm_asset(asset_id: str, db: Session = Depends(get_db)) -> Response:
    asset = db.get(Asset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Файл не найден.")
    if asset.storage_type == "local":
        path = (UPLOAD_DIR / asset.storage_key).resolve()
        if UPLOAD_DIR not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail="Файл не найден.")
        return FileResponse(
            path,
            media_type=asset.mime_type,
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600"},
        )
    try:
        data, mime_type = read_asset(asset)
    except Exception as error:
        logger.error("Asset read failed (%s).", type(error).__name__)
        raise HTTPException(status_code=503, detail="Не удалось прочитать файл из хранилища.") from error
    return Response(
        content=data,
        media_type=mime_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=600"},
    )


@crm.post("/partners/lookup")
async def lookup_partner_by_inn(body: PartnerLookupInput) -> dict[str, str]:
    inn = re.sub(r"\D", "", body.inn)
    if len(inn) not in {10, 12}:
        raise HTTPException(status_code=400, detail="ИНН должен содержать 10 или 12 цифр.")
    api_key = os.environ.get("DADATA_API_KEY")
    if api_key:
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(
                    "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party",
                    headers={"Authorization": f"Token {api_key}", "Content-Type": "application/json"},
                    json={"query": inn, "count": 1},
                )
                response.raise_for_status()
                suggestions = response.json().get("suggestions", [])
            if not suggestions:
                raise HTTPException(status_code=404, detail="Компания по этому ИНН не найдена.")
            suggestion = suggestions[0]
            data = suggestion.get("data") or {}
            management = data.get("management") or {}
            name = (data.get("name") or {}).get("full_with_opf") or suggestion.get("value") or ""
            address = (data.get("address") or {}).get("value") or ""
            director = management.get("name") or "Не указан"
            return {"inn": data.get("inn", inn), "name": name, "address": address, "director": director, "source": "dadata"}
        except HTTPException:
            raise
        except httpx.HTTPError as error:
            logger.warning("DaData lookup failed (%s).", type(error).__name__)
            raise HTTPException(status_code=502, detail="Сервис DaData временно недоступен.") from error
    return {
        "inn": inn,
        "name": "ООО «Иртыш Девелопмент»",
        "address": "644024, Омская область, г. Омск, ул. Иртышская Набережная",
        "director": "Александр Воронов",
        "source": "demo",
    }


app.include_router(crm, prefix="/api/irtyshdev")


def public_site_base(request: Request) -> str:
    configured = os.environ.get("PUBLIC_APP_URL") or os.environ.get("SITE_URL")
    prefix = (os.environ.get("APP_BASE_PATH") or os.environ.get("BASE_PATH") or "").strip()
    prefix = f"/{prefix.strip('/')}" if prefix.strip("/") else ""
    if configured:
        parsed = urlsplit(configured)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise RuntimeError("PUBLIC_APP_URL or SITE_URL must be an absolute HTTP(S) URL.")
        path = parsed.path.rstrip("/")
        if prefix and not path.endswith(prefix):
            path += prefix
        return f"{parsed.scheme}://{parsed.netloc}{path}"
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc)).split(",")[0].strip()
    path = request.scope.get("root_path", "").rstrip("/")
    if prefix and not path.endswith(prefix):
        path += prefix
    return f"{scheme}://{host}{path}"


@app.get("/robots.txt", include_in_schema=False)
def robots_txt(request: Request) -> PlainTextResponse:
    base = public_site_base(request)
    site_path = urlsplit(base).path.rstrip("/")
    blocked = ["/login", "/dashboard", "/inventory", "/bookings", "/clients", "/deals", "/analytics"]
    lines = ["User-agent: *", f"Allow: {site_path}/", *(f"Disallow: {site_path}{path}" for path in blocked), "Disallow: /api/", f"Sitemap: {base}/sitemap.xml"]
    return PlainTextResponse("\n".join(lines) + "\n", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(request: Request) -> Response:
    from xml.sax.saxutils import escape

    base = public_site_base(request)
    urls = "".join(f"<url><loc>{escape(base + path if path != '/' else base + '/')}</loc><changefreq>weekly</changefreq></url>" for path in ("/", "/catalog"))
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})

app.mount(
    "/api/irtyshdev/media",
    CachedMediaFiles(directory=str(STATIC_DIR.resolve()), check_dir=False),
    name="crm-media",
)

frontend_directory = os.environ.get("CRM_STATIC_DIR")
if frontend_directory:
    frontend_root = Path(frontend_directory).resolve()
    frontend_index = frontend_root / "index.html"
    if not frontend_index.is_file():
        raise RuntimeError(f"CRM_STATIC_DIR does not contain index.html: {frontend_root}")

    @app.get("/", include_in_schema=False)
    def serve_frontend_index() -> FileResponse:
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend_route(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Маршрут не найден.")
        candidate = (frontend_root / full_path).resolve()
        if frontend_root not in candidate.parents:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        if candidate.is_file():
            cache_control = (
                "public, max-age=31536000, immutable"
                if "assets" in candidate.relative_to(frontend_root).parts
                else "public, max-age=3600"
            )
            return FileResponse(candidate, headers={"Cache-Control": cache_control})
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})
