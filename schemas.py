"""Recolección, validación y normalización de los datos entrantes."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator

CLIENT_TYPES = ["Distribuidora", "Comercio minorista", "Empresa industrial", "Empresa de servicios",
                "Profesional independiente", "Consumidor particular", "Otro"]
BUDGETS = ["Menos de $500000", "$500000 a $2 millones", "$2 a $10 millones", "Más de $10 millones", "A definir"]
CATEGORIES = ["Componentes electrónicos", "Computadoras", "Periféricos", "Equipamiento industrial",
              "Herramientas", "Accesorios"]


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def normalize_phone(raw: str) -> str:
    d = re.sub(r"\D", "", raw)
    d = d[2:] if d.startswith("00") else d
    if not d.startswith("54"):
        d = "54" + d.lstrip("0")
    if len(d) == 12:           # 54 + 10 dígitos: falta el 9 de celular
        d = "549" + d[2:]
    if not 11 <= len(d) <= 13:
        raise ValueError("Teléfono inválido")
    return "+" + d


def validate_cuit(raw: str) -> str:
    d = re.sub(r"\D", "", raw)
    if len(d) != 11 or d[:2] not in {"20", "23", "24", "27", "30", "33", "34"}:
        raise ValueError("CUIT inválido")
    s = sum(int(x) * w for x, w in zip(d[:10], [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]))
    dv = 11 - s % 11
    dv = 0 if dv == 11 else dv
    if dv == 10 or dv != int(d[10]):
        raise ValueError("CUIT inválido (dígito verificador incorrecto)")
    return f"{d[:2]}-{d[2:10]}-{d[10]}"


class RFQIn(BaseModel):
    # Campos que agrega la página aunque no estén en el formulario
    lead_id: uuid.UUID
    submitted_at: datetime
    # Campos del formulario
    first_name: str = Field(min_length=2, max_length=80)
    last_name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    phone: str | None = None
    company: str = Field(min_length=2, max_length=200)
    cuit: str | None = None
    client_type: Literal[tuple(CLIENT_TYPES)]  # type: ignore
    categories: list[Literal[tuple(CATEGORIES)]] = Field(min_length=1)  # type: ignore
    products: str = Field(min_length=5, max_length=2000)
    quantity: int | None = Field(default=None, gt=0, le=10_000_000)
    budget: Literal[tuple(BUDGETS)] | None = None  # type: ignore
    needed_by: Literal["Inmediatamente", "Dentro de 7 días", "Dentro de 30 días", "Sin fecha definida"]
    notes: str | None = Field(default=None, max_length=2000)
    marketing_consent: bool = False
    website: str = ""  # honeypot anti-bots: debe llegar vacío

    @field_validator("first_name", "last_name")
    @classmethod
    def _names(cls, v):
        v = clean(v)
        if not re.fullmatch(r"[^\W\d_]+(?:[ '\-][^\W\d_]+)*", v):
            raise ValueError("Solo letras, espacios, guiones y apóstrofes")
        return v.title()

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return v.lower().strip()

    @field_validator("company", "products")
    @classmethod
    def _text(cls, v):
        return clean(v)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v):
        return clean(v) or None if v else None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        return normalize_phone(v) if v and v.strip() else None

    @field_validator("cuit")
    @classmethod
    def _cuit(cls, v):
        return validate_cuit(v) if v and v.strip() else None

    @field_validator("categories")
    @classmethod
    def _cats(cls, v):
        return list(dict.fromkeys(v))

    @field_validator("submitted_at")
    @classmethod
    def _date(cls, v):
        v = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if v > now + timedelta(minutes=5) or v < now - timedelta(days=1):
            raise ValueError("Fecha/hora de solicitud fuera de rango")
        return v.astimezone(timezone.utc)
