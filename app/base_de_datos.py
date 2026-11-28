import os
from pymongo import MongoClient

MONGODB_URI = os.getenv("MONGODB_URI")
NOMBRE_BASE_DE_DATOS = os.getenv("MONGODB_DB_NAME", "bot_happy")

_cliente = (
    MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000) if MONGODB_URI else None
)
base_de_datos = _cliente[NOMBRE_BASE_DE_DATOS] if _cliente is not None else None

coleccion_mensajes = base_de_datos["submissions"] if base_de_datos is not None else None
