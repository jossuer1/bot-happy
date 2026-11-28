"""Eventos JSON visibles en los logs de Uvicorn, sin cabeceras de autenticación."""

from contextvars import ContextVar
import json
import logging
import os

id_traza = ContextVar("trace_id", default=None)
id_mensaje = ContextVar("message_id", default=None)
registro = logging.getLogger("uvicorn.error")


def registrar_evento(nombre, *, payload=None, **campos):
    documento = {
        "event": nombre,
        "trace_id": id_traza.get(),
        "message_id": id_mensaje.get(),
        **campos,
    }
    if payload is not None and os.getenv("LOG_JSON_PAYLOADS", "true").lower() == "true":
        documento["payload"] = payload
    registro.info(json.dumps(documento, ensure_ascii=False, default=str))
