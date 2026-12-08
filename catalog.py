"""Lectura/escritura de los .csv de stock y registro de ventas en .txt."""
import csv
from datetime import datetime
import stock_log
from database import BASE_DIR
from schemas import CATEGORIES

CAT_DIR = BASE_DIR / "data_empresa" / "datos_de_stock_y_precios_unitarios"
SALES_TXT = BASE_DIR / "data_empresa" / "ingresos_por_ventas.txt"
LOW_STOCK = 10


def _path(cat):
    return CAT_DIR / (cat.lower().replace(" ", "_") + ".csv")


def read_cat(cat):
    p = _path(cat)
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [{"category": cat, "name": r["Producto"].strip(), "price": float(r["Precio Unitario"]),
                 "stock": int(r["Stock disponible"])} for r in csv.DictReader(f)]


def all_catalog():
    return {c: read_cat(c) for c in CATEGORIES}


def discount_stock(items):
    moves = []
    for cat in {i["category"] for i in items}:
        rows = read_cat(cat)
        for it in (i for i in items if i["category"] == cat):
            for r in rows:
                if r["name"] == it["name"]:
                    before = r["stock"]
                    r["stock"] = max(0, r["stock"] - it["qty"])
                    moves.append((cat, r["name"], before, r["stock"]))
        with open(_path(cat), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Producto", "Precio Unitario", "Stock disponible"])
            w.writerows([[r["name"], r["price"], r["stock"]] for r in rows])
    stock_log.record(moves, "venta")


def register_sale(lead_id, email, total):
    with open(SALES_TXT, "a", encoding="utf-8") as f:
        f.write(f'[VENTA, {datetime.now():%Y-%m-%d %H:%M:%S}, {lead_id}, "{email}", + {total:.2f}]\n')


def save_cat(cat, rows):
    """Guarda la tabla completa de una categoría (edición desde el ERP)."""
    with open(_path(cat), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Producto", "Precio Unitario", "Stock disponible"])
        w.writerows([[r["name"], int(r["price"]) if float(r["price"]).is_integer() else r["price"], r["stock"]] for r in rows])
