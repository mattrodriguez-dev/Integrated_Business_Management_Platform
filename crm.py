"""Pipeline comercial: oportunidades, chat, cotizaciones y API del tablero Kanban."""
import secrets, string, uuid
from collections import Counter
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text as sql_text, String, Text, Integer, DateTime, ForeignKey, Float, JSON, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, Session

import catalog, chatbot
from database import engine, BASE_DIR
from models import Base, Lead, RFQ

STAGES = ["nuevo_lead", "pendiente_contacto", "contactado", "cotizacion_enviada", "venta_ganada", "venta_perdida"]
CLOSED = ("venta_ganada", "venta_perdida")
router = APIRouter()


class Deal(Base):  # oportunidad del pipeline (una por RFQ: nunca se sobrescribe una anterior)
    __tablename__ = "pipeline_opportunities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"), index=True)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfq_requests.id"), unique=True)
    access_code: Mapped[str] = mapped_column(String(16), unique=True)
    stage: Mapped[str] = mapped_column(String(30), default="nuevo_lead")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[str | None] = mapped_column(String(10))  # 'chatbot' | 'vendedor'


class ChatMsg(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipeline_opportunities.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text)


class Quote(Base):  # copia congelada de productos y precios al emitirse
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipeline_opportunities.id"), index=True)
    items: Mapped[list] = mapped_column(JSON)
    total: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def new_opportunity(db, lead, rfq):
    while True:
        code = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(16))
        if not db.scalar(select(Deal.id).where(Deal.access_code == code)):
            break
    db.add(Deal(lead_id=lead.id, rfq_id=rfq.id, access_code=code, stage="nuevo_lead"))
    return code


def migrate():  # agrega la columna closed_by a bases creadas antes del ERP
    with engine.begin() as c:
        c.execute(sql_text("ALTER TABLE pipeline_opportunities ADD COLUMN IF NOT EXISTS closed_by VARCHAR(10)"))
        c.execute(sql_text("UPDATE pipeline_opportunities SET closed_by='chatbot' WHERE closed_by IS NULL AND stage IN ('venta_ganada','venta_perdida') AND id IN (SELECT deal_id FROM chat_messages WHERE text LIKE '¡Compra iniciada!%' OR text LIKE 'Entendido, rechazamos%')"))
        c.execute(sql_text("UPDATE pipeline_opportunities SET closed_by='vendedor' WHERE closed_by IS NULL AND stage IN ('venta_ganada','venta_perdida')"))


def backfill():  # solicitudes anteriores al CRM
    with Session(engine) as db, db.begin():
        for r in db.scalars(select(RFQ).where(~RFQ.id.in_(select(Deal.rfq_id)))).all():
            new_opportunity(db, db.get(Lead, r.lead_id), r)


def _deal(db, code):
    d = db.scalar(select(Deal).where(Deal.access_code == code.strip().upper()))
    if not d:
        raise HTTPException(404, "Código inválido")
    return d


def _say(db, d, role, text):
    db.add(ChatMsg(deal_id=d.id, role=role, text=text))


def _payload(db, d):
    db.flush()
    msgs = db.scalars(select(ChatMsg).where(ChatMsg.deal_id == d.id).order_by(ChatMsg.id)).all()
    return {"stage": d.stage, "messages": [{"role": m.role, "text": m.text} for m in msgs]}


def _set_stage(db, d, stage, by=None):
    if d.stage in CLOSED:
        raise HTTPException(409, "La oportunidad ya está cerrada")
    if stage == "venta_ganada":
        q = db.scalar(select(Quote).where(Quote.deal_id == d.id).order_by(Quote.id.desc()))
        if q:
            catalog.discount_stock(q.items)
            lead = db.get(Lead, d.lead_id)
            catalog.register_sale(str(lead.id), lead.email, q.total)
    d.stage = stage
    d.updated_at = datetime.now(timezone.utc)
    if stage in CLOSED:
        d.closed_by = by or "vendedor"


class CodeIn(BaseModel):
    code: str

class SendIn(CodeIn):
    text: str

class DecisionIn(CodeIn):
    accept: bool

class MoveIn(BaseModel):
    id: str
    stage: str


@router.post("/api/opp/shown")  # la landing mostró el código: Nuevo lead -> Pendiente de contacto
def shown(b: CodeIn):
    with Session(engine) as db, db.begin():
        d = _deal(db, b.code)
        if d.stage == "nuevo_lead":
            d.stage = "pendiente_contacto"
    return {"ok": True}


@router.post("/api/chat/open")
def chat_open(b: CodeIn):
    with Session(engine) as db, db.begin():
        d = _deal(db, b.code)
        if d.stage in ("nuevo_lead", "pendiente_contacto"):
            d.stage = "contactado"
        if not db.scalar(select(ChatMsg.id).where(ChatMsg.deal_id == d.id)):
            cats = db.get(RFQ, d.rfq_id).categories
            _say(db, d, "bot", chatbot.first_message(cats, catalog.all_catalog()))
        return _payload(db, d)


@router.post("/api/chat/send")
def chat_send(b: SendIn):
    with Session(engine) as db, db.begin():
        d = _deal(db, b.code)
        text = b.text.strip()[:1000]
        if d.stage in CLOSED or not text:
            raise HTTPException(409, "Esta solicitud ya fue cerrada." if d.stage in CLOSED else "Mensaje vacío")
        _say(db, d, "user", text)
        cat = catalog.all_catalog()
        items, problems = chatbot.parse_items(text, cat)
        if problems:
            reply = chatbot.stock_message(problems)
        elif items:
            total = sum(i["qty"] * i["unit_price"] for i in items)
            db.add(Quote(deal_id=d.id, items=items, total=total))
            reply = chatbot.quote_message(items, total)
            d.stage = "cotizacion_enviada"
        else:
            db.flush()
            hist = [{"role": "assistant" if m.role == "bot" else "user", "content": m.text} for m in
                    db.scalars(select(ChatMsg).where(ChatMsg.deal_id == d.id).order_by(ChatMsg.id)).all()]
            reply = chatbot.ask_llm(hist, cat)
        _say(db, d, "bot", reply)
        return _payload(db, d)


@router.post("/api/chat/decision")
def decision(b: DecisionIn):
    with Session(engine) as db, db.begin():
        d = _deal(db, b.code)
        if d.stage != "cotizacion_enviada":
            raise HTTPException(409, "No hay una cotización pendiente")
        _set_stage(db, d, "venta_ganada" if b.accept else "venta_perdida", by="chatbot")
        _say(db, d, "bot", "¡Compra iniciada! Un integrante de ventas te contactará para coordinar pago y entrega. ¡Gracias!"
             if b.accept else "Entendido, rechazamos la compra. Si cambiás de idea, escribinos cuando quieras.")
        return _payload(db, d)


@router.get("/crm")
def crm_page():
    return FileResponse(BASE_DIR / "static" / "crm.html")


@router.get("/api/crm/board")
def board():
    with Session(engine) as db:
        rows = db.execute(select(Deal, Lead, RFQ).join(Lead, Lead.id == Deal.lead_id)
                          .join(RFQ, RFQ.id == Deal.rfq_id).order_by(Deal.created_at)).all()
        totals = {q.deal_id: q.total for q in db.scalars(select(Quote).order_by(Quote.id))}
        return [{"id": str(d.id), "stage": d.stage, "name": f"{l.first_name} {l.last_name}", "company": l.company,
                 "email": l.email, "phone": l.phone, "categories": r.categories, "total": totals.get(d.id),
                 "date": d.created_at.strftime("%d/%m %H:%M")} for d, l, r in rows]


@router.post("/api/crm/move")
def move(b: MoveIn):
    if b.stage not in STAGES:
        raise HTTPException(422, "Etapa inválida")
    with Session(engine) as db, db.begin():
        d = db.get(Deal, uuid.UUID(b.id))
        if not d:
            raise HTTPException(404, "No existe")
        _set_stage(db, d, b.stage, by="vendedor")
    return {"ok": True}


@router.get("/api/crm/dashboard")
def dashboard():
    with Session(engine) as db:
        stages = dict(db.execute(select(Deal.stage, func.count()).group_by(Deal.stage)).all())
        last = {}
        for q in db.scalars(select(Quote).order_by(Quote.id)):
            last[q.deal_id] = q
        won = {i for i, in db.execute(select(Deal.id).where(Deal.stage == "venta_ganada"))}
        sold = Counter()
        for did, q in last.items():
            if did in won:
                for it in q.items:
                    sold[it["name"]] += it["qty"]
        prods = [p for rows in catalog.all_catalog().values() for p in rows]
        return {"leads": db.scalar(select(func.count()).select_from(Lead)),
                "active": sum(n for s, n in stages.items() if s not in CLOSED),
                "quotes": db.scalar(select(func.count()).select_from(Quote)),
                "won": stages.get("venta_ganada", 0), "lost": stages.get("venta_perdida", 0),
                "top": [{"name": n, "qty": q} for n, q in sold.most_common(5)],
                "low": [{"name": p["name"], "stock": p["stock"]} for p in prods if 0 < p["stock"] <= catalog.LOW_STOCK],
                "out": [{"name": p["name"]} for p in prods if p["stock"] == 0]}
