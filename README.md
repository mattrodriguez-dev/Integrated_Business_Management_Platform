# Empresa 321! – Plataforma integrada de captación, CRM y ERP

Proyecto de portfolio que simula el circuito comercial de una **distribuidora mayorista B2B** (empresa ficticia):
un cliente pide una cotización desde una landing page, un **chatbot con IA local** lo atiende y arma el presupuesto,
el equipo gestiona la oportunidad en un **CRM Kanban** y un **dashboard ERP** muestra ventas y stock en tiempo real.

## Qué incluye esta plataforma integrada
- Una interfaz comercial para captar solicitudes (landing page y RFQ).
- Una arquitectura de backend, base de datos e integración de componentes.
- Un chatbot basado en un modelo de lenguaje local Qwen2.5-3B-Instruct.
- Acceso a información estructurada mediante CSV.
- Un CRM con un pipeline comercial tipo Kanban.
- Una estructura de gestión empresarial tipo ERP, que está en proceso de ampliarse hacia un ERP completo (ver apartado de Limitaciones conocidas y próximos pasos).

## Qué resuelve
- Captar solicitudes de cotización (RFQ) con datos **validados y normalizados** antes de guardarlos.
- Separar correctamente **lead, solicitud, cliente y oportunidad** (una persona puede pedir varias cotizaciones sin pisar datos anteriores).
- Atender al cliente al instante con un asistente que conoce el catálogo, el stock y los precios, sin enviar datos a servicios externos.
- Seguir cada oportunidad por etapas y medir resultados por período.

## Capturas
**1. Landing page con formulario de cotización (RFQ)**
![Landing page con el formulario RFQ](docs/img/01-landing-formulario-rfq.png)

**2. Asistente Comercial Chatbot: arma el presupuesto y cierra la compra**
![Chat con el asistente comercial](docs/img/02-chatbot-comercial.png)

**3. CRM con pipeline comercial tipo Kanban**
![CRM Kanban](docs/img/03-crm-kanban.png)

**4. Dashboard ERP con estadísticas por período y tablas de stock editables**
![Dashboard ERP](docs/img/04-dashboard-erp.png)

**5. Datos guardados en PostgreSQL (consola psql)**
![Consulta en psql](docs/img/05-postgresql-psql.png)

## Flujo de punta a punta
```mermaid
flowchart LR
  A[Landing: formulario RFQ] -->|POST /api/rfq| B[Validación y normalización]
  B --> C[(PostgreSQL)]
  C --> D[Código de seguimiento de 16 caracteres]
  D --> E[Chatbot con Qwen2.5-3B local]
  E -->|lee| F[(CSV de stock y precios)]
  E --> G[Presupuesto congelado]
  G -->|Iniciar compra| H[Venta ganada]
  G -->|Rechazar| I[Venta perdida]
  H --> J[Descuenta stock + registra ingreso en .txt]
  C --> K[CRM Kanban]
  C --> L[ERP Dashboard]
  F --> L
  J --> L
```

Etapas del pipeline: **Nuevo lead → Pendiente de contacto → Contactado → Cotización enviada → Venta ganada / Venta perdida**.
Un vendedor puede mover las tarjetas a mano (arrastrar y soltar) cuando gestiona la venta por correo.

## Tecnologías y por qué se eligieron
| Capa | Tecnología | Cuándo conviene usarla |
|---|---|---|
| Backend | **Python + FastAPI + Uvicorn** | APIs rápidas con validación automática y documentación; ideal para prototipar y para integrar IA. |
| Validación | **Pydantic** | Validar y normalizar en el borde del sistema (CUIT con dígito verificador, teléfonos `+549…`, listas cerradas). |
| Base de datos | **PostgreSQL** | Datos relacionales con integridad (leads → solicitudes → oportunidades → cotizaciones), transacciones y consultas analíticas. |
| ORM / driver | **SQLAlchemy 2.0 + Psycopg 3** | Modelar tablas y relaciones en Python sin perder el control de SQL. |
| IA | **Qwen2.5-3B-Instruct** (local, 4-bit con `bitsandbytes`) sobre **PyTorch + Transformers** | Cuando los datos no deben salir de la empresa, se busca costo fijo o se necesita funcionar sin internet. A cambio exige GPU y rinde menos que modelos grandes. |
| Frontend | **HTML, CSS y JavaScript sin frameworks** (gráficos en SVG) | Interfaces livianas, sin build ni dependencias, fáciles de desplegar junto al backend. |
| Datos operativos | **CSV y TXT** | Catálogo y registro de ventas simples y editables para un prototipo; en producción se migrarían a tablas. |

## Decisiones de diseño
- **Una oportunidad por cada RFQ**: una nueva solicitud nunca sobrescribe una anterior.
- **Cotización congelada**: se guarda una copia de productos y precios al emitirla; cambiar el catálogo después no la altera.
- **Reglas determinísticas antes que IA**: el stock, los precios y los totales los calcula el sistema; el modelo solo conversa. Así no inventa cifras.
- **Honeypot anti-bots** y rangos de fecha validados en el servidor.

## Estructura
```
main.py          # app FastAPI, endpoint RFQ, páginas y arranque
models.py        # leads, rfq_requests, customers, opportunities
crm.py           # pipeline, chat, cotizaciones, API del Kanban
erp.py           # estadísticas por período y edición de stock/precios
chatbot.py       # mensajes, detección de compra y modelo local
catalog.py       # lectura/escritura de CSV y registro de ventas
schemas.py       # validación y normalización (Pydantic)
static/          # index.html (landing), crm.html, erp.html
data_empresa/    # CSV de ejemplo de stock y precios
chatbot_config_files/prompt.txt   # instrucciones y descripciones de productos
```

## Instalación (Windows, Python 3.10)
1. Instalar **PostgreSQL** y crear la base: `CREATE DATABASE empresa321 ENCODING 'UTF8' TEMPLATE template0;`
2. Crear y activar el entorno: `python -m venv venv310` y `venv310\Scripts\activate`
3. Instalar PyTorch con CUDA 12.6 y luego el resto de dependencias:
   ```
   python -m pip install torch==2.6.0 torchvision==0.21.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu126 --extra-index-url https://pypi.org/simple
   pip install -r requirements.txt
   ```
4. Copiar `.env.example` a `.env` y completar `DATABASE_URL` (codificar caracteres especiales de la contraseña).
5. Descargar el modelo: `python download_model.py`
6. Iniciar: `uvicorn main:app`

Páginas de uso: `http://localhost:8000` (landing page), `/crm` (pipeline comercial tipo Kanban), `/erp` (dashboard).

Sin GPU el chatbot funciona en CPU, pero es considerablemente más lento. 
Este sistema fue testeado con éxito en una NVIDIA GeForce RTX 3050 VRAM 6GB usando la configuración de parámetros definidas en el programa.

## Limitaciones conocidas y próximos pasos
- Valorización y clasificación ABC: actualmente, el análisis ABC utiliza el campo price, correspondiente al precio de venta al cliente. Por lo tanto, la clasificación representa la participación de cada producto en el valor comercial del inventario actual, y no su costo de adquisición ni su valor de consumo. En futuras versiones incorporaré información de costos para implementar una valorización del inventario mediante métodos **FIFO**, **LIFO** o **PPP (Precio Promedio Ponderado)**, y permitir distintos criterios de análisis ABC.
- Autenticación y autorización: los módulos `/crm` y `/erp` todavía **no cuentan con autenticación**. Está previsto incorporar un sistema de inicio de sesión y control de acceso basado en roles (RBAC), para gestionar los permisos sobre las distintas funcionalidades.
- Conversión de leads: las tablas `customers` y `opportunities` ya están definidas en la base de datos, pero todavía no está implementado el flujo completo de conversión de un lead en cliente y su posterior vinculación con una oportunidad comercial.
- Modelo de datos comerciales: actualmente, la información de empresa y contacto se encuentra representada conjuntamente en la entidad lead. En futuras versiones evaluaré su separación en entidades independientes para mejorar la normalización y permitir gestionar múltiples contactos por empresa.
- Persistencia de inventario y ventas: actualmente, el stock y las ventas se almacenan en archivos, sin mecanismos de control de concurrencia ni garantías transaccionales. Está prevista su migración a PostgreSQL para centralizar la persistencia, asegurar la integridad de los datos y permitir operaciones concurrentes.
- Migraciones y testing: todavía no se implementaron migraciones de esquema mediante **Alembic** ni pruebas automatizadas. Ambas funcionalidades están previstas para mejorar la mantenibilidad, la trazabilidad de los cambios y la confiabilidad del sistema.

## Autor
**Matías Nicolás Rodríguez** · [GitHub](https://github.com/mattrodriguez-dev) · [LinkedIn](https://www.linkedin.com/in/matias-nicolas-rodriguez-906721408/)
