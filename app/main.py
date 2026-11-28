import hashlib
import hmac
import json
import os
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from app.recepcion import procesar_mensaje
from app.trazabilidad import registrar_evento, id_traza, id_mensaje

app = FastAPI(title="Bot Happy - Ubicaciones y notas de voz")


@app.get("/")
def consultar_estado():
    return {"status": "ok", "message": "Servidor de WhatsApp activo"}


@app.get("/webhook")
def verificar_webhook(
    modo: str = Query(None, alias="hub.mode"),
    desafio: str = Query(None, alias="hub.challenge"),
    token_recibido: str = Query(None, alias="hub.verify_token"),
):
    token = os.getenv("VERIFY_TOKEN")
    if token and modo == "subscribe" and token_recibido == token and desafio:
        return PlainTextResponse(desafio)
    raise HTTPException(status_code=403, detail="Verificación inválida")


@app.post("/webhook")
async def recibir_webhook(solicitud: Request):
    secreto = os.getenv("WHATSAPP_APP_SECRET")
    if not secreto:
        raise HTTPException(
            status_code=503, detail="Falta configurar WHATSAPP_APP_SECRET"
        )
    cuerpo = await solicitud.body()
    firma_esperada = (
        "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    )
    if not hmac.compare_digest(
        solicitud.headers.get("x-hub-signature-256", ""), firma_esperada
    ):
        raise HTTPException(status_code=403, detail="Firma inválida")
    try:
        datos = json.loads(cuerpo)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido")
    if (
        not isinstance(datos, dict)
        or datos.get("object") != "whatsapp_business_account"
    ):
        raise HTTPException(status_code=400, detail="Evento de WhatsApp inválido")

    contexto_traza = id_traza.set(uuid4().hex)
    try:
        return await procesar_evento(datos)
    finally:
        id_traza.reset(contexto_traza)


async def procesar_evento(datos):
    registrar_evento("webhook.received", payload=datos)
    hubo_fallos = False
    for entrada in datos.get("entry", []):
        for cambio in entrada.get("changes", []):
            valor = cambio.get("value", {})
            for mensaje in valor.get("messages", []):
                contexto_mensaje = id_mensaje.set(mensaje.get("id"))
                try:
                    registrar_evento(
                        "message.processing", message_type=mensaje.get("type")
                    )
                    await run_in_threadpool(procesar_mensaje, mensaje)
                except Exception as error:
                    registrar_evento("message.failed", error_type=type(error).__name__)
                    hubo_fallos = True
                finally:
                    id_mensaje.reset(contexto_mensaje)
    registrar_evento("webhook.response", http_status=503 if hubo_fallos else 200)
    if hubo_fallos:
        raise HTTPException(
            status_code=503, detail="No se procesaron todos los mensajes; reintentar"
        )
    return {"status": "success"}
