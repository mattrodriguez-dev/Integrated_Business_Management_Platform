"""ERP: estadísticas por período (ingresos_por_ventas.txt + base de datos) y edición de stock/precios (.csv)."""
import re
import threading
from datetime import date, timedelta
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import catalog
from crm import Deal, Quote
from database import engine, BASE_DIR
from models import Lead
import stock_log
from stock_log import StockMove
from schemas import CATEGORIES, CLIENT_TYPES

router = APIRouter()
_edit_lock = threading.Lock()
LINE = re.compile(r'^\[VENTA,\s*(\d{4}-\d{2}-\d{2})\s+\d{2}:\d{2}:\d{2},\s*[0-9a-fA-F-]{36},\s*".*",\s*\+\s*([\d.]+)\]\s*$')
CHATBOT, SELLER = "Asistente Comercial Chatbot", "Personal de venta"


def sales_txt():
    out = []
    if catalog.SALES_TXT.exists():
        for ln in catalog.SALES_TXT.read_text(encoding="utf-8").splitlines():
            m = LINE.match(ln.strip())
            if m:
                out.append((date.fromisoformat(m[1]), float(m[2])))
    return out


def _share(d):
    total = sum(d.values())
    return [{"name": k, "amount": round(v, 2), "pct": round(100 * v / total, 1) if total else 0} for k, v in d.items()], round(total, 2)


@router.get("/erp")
def erp_page():
    return FileResponse(BASE_DIR / "static" / "erp.html")


@router.get("/api/erp/summary")
def summary(start: date, end: date):
    if end < start or (end - start).days > 730:
        raise HTTPException(422, "Rango de fechas inválido")
    n = (end - start).days + 1
    pstart = start - timedelta(days=n)
    daily = {}
    for d, v in sales_txt():
        daily[d] = daily.get(d, 0) + v

    def cumulative(s):
        acc, out = 0, []
        for i in range(n):
            acc += daily.get(s + timedelta(days=i), 0)
            out.append(round(acc, 2))
        return out

    with Session(engine) as db:
        last = {}
        for q in db.scalars(select(Quote).order_by(Quote.id)):
            last[q.deal_id] = q
        won = db.execute(select(Deal, Lead).join(Lead, Lead.id == Deal.lead_id).where(Deal.stage == "venta_ganada")).all()
    ct, cat, ch = {t: 0.0 for t in CLIENT_TYPES}, {c: 0.0 for c in CATEGORIES}, {SELLER: 0.0, CHATBOT: 0.0}
    for d, l in won:
        q = last.get(d.id)
        if not q or not d.updated_at or not start <= d.updated_at.astimezone().date() <= end:
            continue
        ct[l.client_type] = ct.get(l.client_type, 0) + q.total
        for it in q.items:
            cat[it["category"]] = cat.get(it["category"], 0) + it["qty"] * it["unit_price"]
        ch[CHATBOT if d.closed_by == "chatbot" else SELLER] += q.total
    ct_list, ct_total = _share(ct)
    ch_list, ch_total = _share(ch)
    top = sorted(([k, round(v, 2)] for k, v in cat.items() if v > 0), key=lambda x: -x[1])[:6]
    return {"labels": [(start + timedelta(days=i)).isoformat() for i in range(n)],
            "current": cumulative(start), "previous": cumulative(pstart),
            "client_types": ct_list, "client_total": ct_total,
            "channels": ch_list, "channel_total": ch_total,
            "categories": [{"name": k, "amount": v} for k, v in top]}


@router.get("/api/erp/catalog")
def get_catalog():
    return {c: [{"name": p["name"], "price": p["price"], "stock": p["stock"]} for p in rows]
            for c, rows in catalog.all_catalog().items()}


class EditIn(BaseModel):
    category: str
    index: int
    name: str | None = None
    price: float | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)


@router.post("/api/erp/catalog/edit")
def edit_catalog(b: EditIn):
    if b.category not in CATEGORIES:
        raise HTTPException(404, "Categoría inexistente")
    with _edit_lock:
        rows = catalog.read_cat(b.category)
        if not 0 <= b.index < len(rows):
            raise HTTPException(404, "Producto inexistente")
        r = rows[b.index]
        old_name, old_stock = r["name"], r["stock"]
        if b.name is not None:
            name = " ".join(b.name.split())
            if not name or len(name) > 200:
                raise HTTPException(422, "Nombre inválido")
            for c, cr in catalog.all_catalog().items():
                for i, p in enumerate(cr):
                    if (c, i) != (b.category, b.index) and p["name"].lower() == name.lower():
                        raise HTTPException(409, "Ya existe un producto con ese nombre")
            r["name"] = name
        if b.price is not None:
            r["price"] = b.price
        if b.stock is not None:
            r["stock"] = b.stock
        catalog.save_cat(b.category, rows)
        if r["name"] != old_name:
            stock_log.rename(b.category, old_name, r["name"])
        if r["stock"] != old_stock:
            stock_log.record([(b.category, r["name"], old_stock, r["stock"])], "edición")
    return {"ok": True, "name": r["name"], "price": r["price"], "stock": r["stock"]}


@router.get("/api/erp/stock-history")
def stock_history(category: str, product: str, start: date, end: date):
    if end < start or (end - start).days > 730:
        raise HTTPException(422, "Rango de fechas inválido")
    cur = next((p["stock"] for p in catalog.read_cat(category) if p["name"] == product), None)
    if cur is None:
        raise HTTPException(404, "Producto inexistente")
    with Session(engine) as db:
        moves = db.scalars(select(StockMove).where(StockMove.category == category, StockMove.product == product)
                           .order_by(StockMove.id)).all()
    dated = [(m.at.astimezone().date(), m) for m in moves]
    today = date.today()

    def on(day):  # stock al final de ese día
        if day >= today:
            return cur
        last = None
        for d, m in dated:
            if d <= day:
                last = m
            else:
                break
        return last.after if last else (moves[0].before if moves else cur)

    n = (end - start).days + 1
    days = [start + timedelta(days=i) for i in range(n)]
    return {"labels": [d.isoformat() for d in days], "values": [on(d) for d in days]}


@router.get("/api/erp/abc")
def abc():
    """Clasificación ABC del inventario actual por valor (stock x precio): A = 80 % del valor, B = 15 %, C = 5 %."""
    prods = [p for rows in catalog.all_catalog().values() for p in rows]
    items = sorted(({"name": p["name"], "category": p["category"], "stock": p["stock"], "price": p["price"],
                     "value": round(p["stock"] * p["price"], 2)} for p in prods if p["stock"] > 0),
                   key=lambda x: -x["value"])
    total = sum(i["value"] for i in items)
    cum = 0.0
    for i in items:
        before = 100 * cum / total if total else 100
        i["cls"] = "A" if before < 80 else "B" if before < 95 else "C"
        cum += i["value"]
        i["cum"] = round(100 * cum / total, 1) if total else 0
    summ = {k: {"count": 0, "value": 0.0} for k in "ABC"}
    for i in items:
        summ[i["cls"]]["count"] += 1
        summ[i["cls"]]["value"] += i["value"]
    for s in summ.values():
        s["pct_items"] = round(100 * s["count"] / len(items), 1) if items else 0
        s["pct_value"] = round(100 * s["value"] / total, 1) if total else 0
        s["value"] = round(s["value"], 2)
    return {"items": items, "summary": summ, "total": round(total, 2), "out_of_stock": len(prods) - len(items)}
