from __future__ import annotations

import io
import os
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _register_cyrillic_font() -> str:
    candidates = [
        os.environ.get("CRM_PDF_FONT"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            if "IrtyshSans" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("IrtyshSans", candidate))
            return "IrtyshSans"
    return "Helvetica"


def property_offer_pdf(
    *,
    project_name: str,
    project_address: str,
    code: str,
    property_type: str,
    area: float,
    rooms: int | None,
    floor: int | None,
    price: int,
    mortgage_program: str,
    annual_rate: float,
    down_payment: int,
    monthly_payment: int,
    term_years: int,
    project_image_path: Path | str | None = None,
    plan_image_path: Path | str | None = None,
) -> bytes:
    font = _register_cyrillic_font()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=48,
        leftMargin=48,
        topMargin=50,
        bottomMargin=46,
        title=f"Предложение по объекту {code}",
        author="Иртыш Девелопмент",
    )
    styles = getSampleStyleSheet()
    styles["Title"].fontName = font
    styles["Title"].fontSize = 24
    styles["Title"].textColor = colors.HexColor("#111827")
    styles["Normal"].fontName = font
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 16
    styles["Heading2"].fontName = font
    styles["Heading2"].textColor = colors.HexColor("#064E3B")

    items: list[object] = [
        Paragraph("ИРТЫШ ДЕВЕЛОПМЕНТ", styles["Normal"]),
        Spacer(1, 24),
    ]
    if project_image_path and Path(project_image_path).is_file():
        items.extend(
            [
                Image(str(project_image_path), width=499, height=220, kind="proportional"),
                Spacer(1, 16),
            ]
        )
    items.extend(
        [
        Paragraph("Предложение по недвижимости", styles["Title"]),
        Spacer(1, 8),
        Paragraph(f"{project_name} · {project_address}", styles["Normal"]),
        Spacer(1, 20),
        ]
    )
    type_label = {"apartment": "Квартира", "house": "Дом", "land": "Участок"}.get(property_type, "Объект")
    rows = [
        ["Объект", code],
        ["Тип", type_label],
        ["Площадь", f"{area:.1f} {'сот.' if property_type == 'land' else 'м²'}"],
        ["Комнаты", str(rooms) if rooms is not None else "—"],
        ["Этаж", str(floor) if floor is not None else "—"],
        ["Стоимость", f"{price:,.0f} ₽".replace(",", " ")],
        [f"Цена за {'сотку' if property_type == 'land' else 'м²'}", f"{round(price / area):,.0f} ₽".replace(",", " ")],
    ]
    table = Table(rows, colWidths=[140, 320], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#64748B")),
                ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor("#111827")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    items.extend([table, Spacer(1, 24), Paragraph("Расчёт ипотеки", styles["Heading2"])])
    program_label = {
        "family": "Семейная ипотека",
        "it": "IT-ипотека",
        "standard": "Стандартная программа",
    }.get(mortgage_program, "Семейная ипотека")
    items.extend(
        [
            Paragraph(
                f"{program_label}: ставка {annual_rate:g}% годовых · первоначальный взнос "
                f"{down_payment:,.0f} ₽ · срок {term_years} лет · ориентировочный платёж "
                f"{monthly_payment:,.0f} ₽ в месяц."
                .replace(",", " "),
                styles["Normal"],
            ),
            Spacer(1, 26),
            Paragraph("Омск · Подробности и условия уточняйте у менеджера отдела продаж.", styles["Normal"]),
        ]
    )
    if plan_image_path and Path(plan_image_path).is_file():
        items.extend(
            [
                PageBreak(),
                Paragraph(f"Планировка объекта · {code}", styles["Heading2"]),
                Spacer(1, 12),
                Image(str(plan_image_path), width=499, height=540, kind="proportional"),
            ]
        )
    doc.build(items)
    return buffer.getvalue()


def booking_contract_pdf(
    *,
    project_name: str,
    project_address: str,
    code: str,
    client_name: str,
    property_type: str,
    area: float,
    price: int,
    booking_kind: str,
    created_at: str,
    expires_at: str | None,
) -> bytes:
    font = _register_cyrillic_font()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=48,
        leftMargin=48,
        topMargin=50,
        bottomMargin=46,
        title=f"Предварительный документ бронирования {code}",
        author="Иртыш Девелопмент",
    )
    styles = getSampleStyleSheet()
    styles["Title"].fontName = font
    styles["Title"].fontSize = 20
    styles["Title"].textColor = colors.HexColor("#111827")
    styles["Normal"].fontName = font
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 16
    styles["Heading2"].fontName = font
    styles["Heading2"].textColor = colors.HexColor("#064E3B")

    kind_label = "Устная бронь" if booking_kind == "oral" else "Платное бронирование"
    type_label = {"apartment": "квартира", "house": "дом", "land": "земельный участок"}.get(property_type, "объект")
    story: list[object] = [
        Paragraph("ИРТЫШ ДЕВЕЛОПМЕНТ", styles["Normal"]),
        Spacer(1, 24),
        Paragraph("Заявка на оформление бронирования", styles["Title"]),
        Spacer(1, 16),
        Paragraph(
            f"Предварительный документ по объекту «{code}» проекта «{project_name}», "
            f"адрес: {project_address}.",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph(
            f"Покупатель: {client_name}. Объект: {type_label}, площадь "
            f"{area:.1f} {'сот.' if property_type == 'land' else 'м²'}. "
            f"Стоимость по текущему прайсу: {price:,.0f} ₽. Статус: {kind_label}."
            .replace(",", " "),
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph(
            f"Создано: {created_at}. "
            f"{f'Срок бронирования до: {expires_at}.' if expires_at else 'Срок действия уточняется менеджером.'}",
            styles["Normal"],
        ),
        Spacer(1, 22),
        Paragraph("Дальнейшие действия", styles["Heading2"]),
        Paragraph(
            "Менеджер отдела продаж уточняет необходимые документы, порядок расчётов и условия "
            "сделки. Настоящий файл является предварительным демо-макетом и сам по себе не "
            "создаёт юридических обязательств. Финальную форму договора и реквизиты необходимо "
            "проверить у юриста застройщика.",
            styles["Normal"],
        ),
        Spacer(1, 34),
        Paragraph("Менеджер отдела продаж ____________________     Покупатель ____________________", styles["Normal"]),
    ]
    doc.build(story)
    return buffer.getvalue()
