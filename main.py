import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

import chatbot
import crm
import erp
from database import engine, BASE_DIR
from models import Base, Lead, RFQ
from schemas import RFQIn

Base.metadata.create_all(engine)  # en producción: usar Alembic
crm.migrate()
crm.backfill()

@asynccontextmanager
async def lifespan(app):
    # el servidor ya atiende mientras el modelo se carga; el chat espera si todavía no terminó
    threading.Thread(target=chatbot.preload, daemon=True).start()
    yield


app = FastAPI(title="Empresa 321! – RFQ + CRM", lifespan=lifespan)
app.include_router(crm.router)
app.include_router(erp.router)


@app.post("/api/rfq", status_code=201)
def create_rfq(data: RFQIn):
    if data.website:  # honeypot
        return {"ok": True}
    with Session(engine) as db, db.begin():
        lead = db.scalar(select(Lead).where(Lead.email == data.email))
        if lead is None:
            if db.get(Lead, data.lead_id):
                raise HTTPException(409, "Identificador de lead ya utilizado")
            lead = Lead(id=data.lead_id, first_name=data.first_name, last_name=data.last_name,
                        email=data.email, phone=data.phone, company=data.company, cuit=data.cuit,
                        client_type=data.client_type, marketing_consent=data.marketing_consent)
            db.add(lead)
        else:
            lead.phone = data.phone or lead.phone
            lead.cuit = data.cuit or lead.cuit
            lead.marketing_consent = lead.marketing_consent or data.marketing_consent
        rfq = RFQ(lead=lead, submitted_at=data.submitted_at, categories=data.categories,
                  products=data.products, quantity=data.quantity, budget=data.budget,
                  needed_by=data.needed_by, notes=data.notes)
        db.add(rfq)
        db.flush()
        code = crm.new_opportunity(db, lead, rfq)  # una oportunidad nueva por cada RFQ
        return {"ok": True, "lead_id": str(lead.id), "rfq_id": str(rfq.id), "code": code}


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(BASE_DIR / "multimedia_resources" / "icons" / "landing_page_icon.png")


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.mount("/multimedia_resources", StaticFiles(directory=BASE_DIR / "multimedia_resources"), name="media")
