"""Historial de movimientos de stock (para graficar la evolución de cada producto en el ERP)."""
from datetime import datetime
from sqlalchemy import String, Integer, DateTime, func, update
from sqlalchemy.orm import Mapped, mapped_column, Session
from database import engine
from models import Base


class StockMove(Base):
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    category: Mapped[str] = mapped_column(String(60))
    product: Mapped[str] = mapped_column(String(200), index=True)
    before: Mapped[int] = mapped_column(Integer)
    after: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))  # 'venta' | 'edición'


def record(moves, reason):
    """moves: lista de (categoría, producto, stock_antes, stock_después). Nunca interrumpe la operación principal."""
    moves = [m for m in moves if m[2] != m[3]]
    if not moves:
        return
    try:
        with Session(engine) as db, db.begin():
            db.add_all(StockMove(category=c, product=p, before=b, after=a, reason=reason) for c, p, b, a in moves)
    except Exception as e:
        print("No se pudo registrar el movimiento de stock:", e)


def rename(category, old, new):
    try:
        with Session(engine) as db, db.begin():
            db.execute(update(StockMove).where(StockMove.category == category, StockMove.product == old).values(product=new))
    except Exception as e:
        print("No se pudo renombrar el historial de stock:", e)
