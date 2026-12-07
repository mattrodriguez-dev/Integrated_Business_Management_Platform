"""Asistente comercial: mensaje inicial, detección de compra y respuestas con Qwen2.5-3B-Instruct."""
import gc
import os
import random
import re
import threading
import unicodedata
from database import BASE_DIR

PHRASE = "Armame una lista de productos y cantidades de cada uno."
MODEL_DIR = BASE_DIR / "llm_models" / "Qwen2.5-3B-Instruct"
_llm = None
_lock = threading.Lock()


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def money(x):
    return "$" + f"{x:,.0f}".replace(",", ".")


# --- Variantes de mensajes (se elige una al azar para dar más naturalidad) ---
# Mantener en todas las variantes la idea de "cantidades en números" y "nombre del producto":
# el sistema detecta la compra cuando el cliente escribe cantidad + producto.
_SALUDOS = [
    "¡Tu solicitud de cotización fue registrada correctamente!",
    "¡Listo! Ya registramos tu solicitud de cotización.",
    "¡Recibimos tu solicitud de cotización sin problemas!",
]
_INTROS = [
    ("Soy un asistente automático basando en IA, si querés puedo ayudarte a gestionar tu compra rápidamente desde aquí.",
     "O si preferís, también podés esperar a que un integrante de nuestro departamento de ventas se comunique con vos por correo electrónico."),
    ("Soy un asistente de IA y puedo ayudarte a armar tu compra ahora mismo, sin esperas.",
     "Si preferís, también podés esperar a que alguien de nuestro equipo de ventas te escriba a tú correo electrónico."),
    ("Soy el asistente virtual de Empresa 321! y puedo encargarme de tu compra de forma rápida desde este chat.",
     "Si te resulta más cómodo, puedes esperar a que un integrante del departamento de ventas te contacte por correo electrónico."),
]
_LISTAS = [
    "De momento, te paso una lista de precios basándome en las categorías que seleccionaste en el formulario de solicitud de cotización (RFQ).",
    "Mientras tanto, te comparto los precios de las categorías que elegiste en el formulario de cotización (RFQ).",
    "Para ir adelantando, acá tenés la lista de precios de las categorías que marcaste en tu solicitud (RFQ).",
]
_CIERRES = [
    ("Indicame qué cantidades (en números) y de qué productos estarías buscando para comprar, y armaré tu compra.",
     "Si querés saber información acerca de alguno de estos productos preguntame indicando el nombre del producto particular y te responderé."),
    ("Decime en qué cantidades (en números) y que productos necesitás, y me encargo de armar tu compra.",
     "Si tenés dudas sobre algún producto, preguntame por su nombre y te cuento más."),
    ("Indicame qué cantidades (en números) y de qué productos estas buscando, y en instantes preparo tu compra.",
     "Y si querés más información de algún producto en particular, consultame indicando su nombre y te respondo."),
]
_STOCK_TITULOS = [
    "Por el momento no tenemos stock suficiente para algunos productos:",
    "Lamentablemente para algunos de los productos que pediste no tenemos suficiente stock:",
    "Tenemos faltante de stock de algunos de los productos que pediste:",
]
_STOCK_LINEAS = [
    "- {name}: pediste {asked} y hoy solo tenemos {stock} disponibles.",
    "- {name}: pediste {asked}, pero solo nos quedan {stock} en stock.",
    "- {name}: pediste {asked} unidades y la disponibilidad actual es de {stock}.",
]
_STOCK_PREGUNTAS = [
    "¿Cómo querés continuar? Podemos ajustar la cantidad o/y elegir otro producto.",
    "¿Qué preferís hacer? Podemos reducir la cantidad o/y sumar otro producto.",
    "¿Cómo seguimos? Podés ajustar la cantidad o elegir otro producto parecido.",
]


def first_message(categories, cat):
    intro = random.choice(_INTROS)
    cierre = random.choice(_CIERRES)
    out = [random.choice(_SALUDOS), intro[0], intro[1], "", random.choice(_LISTAS), ""]
    for c in categories:
        out.append(f"[{c}]")
        out += [f"{p['name']} | {money(p['price'])} | {p['stock']} en stock" for p in cat.get(c, [])]
        out.append("")
    out += list(cierre)
    return "\n".join(out)


def parse_items(text, cat):
    """Detecta 'cantidad + producto'. Devuelve (items, problemas de stock)."""
    prods = [p for rows in cat.values() for p in rows]
    items, problems = {}, []
    for seg in re.split(r"[\n,;]+|\s+y\s+", norm(text)):
        full = [p for p in prods if norm(p["name"]) in seg]
        if full:
            cands = full
        else:
            cands = [p for p in prods if all(t in seg for t in
                     [w for w in norm(p["name"]).split()[:2] if w.isalpha() and len(w) > 2])
                     and any(w.isalpha() and len(w) > 2 for w in norm(p["name"]).split()[:2])]
        if len(cands) != 1:
            continue
        p = cands[0]
        rest = seg.replace(norm(p["name"]), "")
        m = re.search(r"\d+", rest)
        if not m:
            continue
        qty = int(m.group())
        if qty <= 0:
            continue
        if qty > p["stock"]:
            problems.append({"name": p["name"], "asked": qty, "stock": p["stock"]})
        else:
            it = items.setdefault(p["name"], {"category": p["category"], "name": p["name"], "qty": 0, "unit_price": p["price"]})
            it["qty"] += qty
    return list(items.values()), problems


def stock_message(problems):
    linea = random.choice(_STOCK_LINEAS)
    lines = [linea.format(**p) for p in problems]
    return (random.choice(_STOCK_TITULOS) + "\n" + "\n".join(lines) + "\n" +
            random.choice(_STOCK_PREGUNTAS) + "\n" + PHRASE)


def quote_message(items, total):
    lines = [f"{i['qty']} x {i['name']} — {money(i['unit_price'])} c/u = {money(i['qty'] * i['unit_price'])}" for i in items]
    return "Este es tu presupuesto:\n" + "\n".join(lines) + f"\nTOTAL: {money(total)}\n\n¿Querés iniciar la compra?"


def system_prompt(cat):
    base = (BASE_DIR / "chatbot_config_files" / "prompt.txt").read_text(encoding="utf-8")
    stock = ["", "CATÁLOGO ACTUAL (Producto | Precio unitario | Stock):"]
    for c, rows in cat.items():
        stock.append(f"[{c}]")
        stock += [f"{p['name']} | {money(p['price'])} | {p['stock']}" for p in rows]
    return base + "\n".join(stock)


# --- Carga del modelo: misma estrategia que local_llm_gui.py (4-bit NF4 por defecto) ---
QUANT = os.environ.get("LLM_QUANT", "4-bit")  # "4-bit" | "8-bit" | "FP16"
GEN = dict(temperature=0.3, top_p=0.8, top_k=20, repetition_penalty=1.05, max_new_tokens=400)
# temperature baja (0.3) para que no invente precios; tu GUI usa 0.7 para chat general.


def _patch_bitsandbytes_meta_tensor_bug():
    """Parche de tu GUI: evita 'Tensor.item() cannot be called on meta tensors' al cargar en 4-bit."""
    try:
        import torch
        from bitsandbytes.functional import QuantState
    except Exception:
        return
    if getattr(QuantState, "_patched", False):
        return
    orig = QuantState.as_dict

    def patched(self, packed=False):
        try:
            return orig(self, packed=packed)
        except RuntimeError as exc:
            if "meta tensors" not in str(exc):
                raise
            objs = [self] + ([self.state2] if getattr(self, "state2", None) is not None else [])
            restore = []
            for o in objs:
                for n, v in list(vars(o).items()):
                    if isinstance(v, torch.Tensor) and v.device.type == "meta":
                        setattr(o, n, torch.zeros(v.shape, dtype=v.dtype, device="cpu"))
                        restore.append((o, n, v))
            try:
                return orig(self, packed=packed)
            finally:
                for o, n, v in restore:
                    setattr(o, n, v)

    QuantState.as_dict = patched
    QuantState._patched = True


def _load():
    global _llm
    if _llm is not None:
        return _llm
    with _lock:
        if _llm is not None:
            return _llm
        return _load_locked()


def _load_locked():
    global _llm
    _llm = False
    if not MODEL_DIR.exists():
        print("Modelo no encontrado en", MODEL_DIR)
        return _llm
    try:
        import gc
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
        gc.collect()
        tok = AutoTokenizer.from_pretrained(str(MODEL_DIR), local_files_only=True, trust_remote_code=False)
        kw = dict(local_files_only=True, low_cpu_mem_usage=True, trust_remote_code=False)
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            kw.update(device_map="auto", torch_dtype=torch.float16)
            if QUANT == "4-bit":
                _patch_bitsandbytes_meta_tensor_bug()
                kw["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
                free, _ = torch.cuda.mem_get_info(0)
                kw["max_memory"] = {0: int(free * 0.85), "cpu": 0}  # 4-bit no admite offload a CPU
            elif QUANT == "8-bit":
                kw["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True)
        else:
            print("Sin GPU CUDA: el modelo corre en CPU (lento).")
            kw["torch_dtype"] = torch.bfloat16
        _llm = (tok, AutoModelForCausalLM.from_pretrained(str(MODEL_DIR), **kw))
    except Exception as e:
        print("No se pudo cargar el modelo:", e)
        _llm = False
    return _llm


def preload():
    """Carga el modelo al arrancar el servidor y hace una generación corta de calentamiento."""
    print("Cargando el modelo en segundo plano...")
    if _load():
        try:
            ask_llm([{"role": "user", "content": "Hola"}], {})
            print("Modelo cargado y listo para responder.")
        except Exception as e:
            print("Modelo cargado, pero falló el calentamiento:", e)


def ask_llm(history, cat):
    llm = _load()
    if not llm:
        return "Por ahora el asistente de IA no está disponible, pero podés pedirme productos y cantidades.\n" + PHRASE
    import torch
    tok, model = llm
    msgs = [{"role": "system", "content": system_prompt(cat)}] + history[-10:]
    text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    dev = next(model.parameters()).device
    inputs = {k: v.to(dev) for k, v in tok(text, return_tensors="pt").items()}
    with _lock, torch.inference_mode():
        out = model.generate(**inputs, do_sample=GEN["temperature"] > 0, pad_token_id=tok.eos_token_id, **GEN)
    reply = tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    return reply if reply.endswith(PHRASE) else reply + "\n" + PHRASE
