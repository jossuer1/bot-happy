"""Recorrido real de prueba en WhatsApp; una respuesta por mensaje recibido."""

import json
import os

from app.whatsapp_flows import crear_flow_atencion


def crear_texto(cuerpo):
    return {"type": "text", "text": {"body": cuerpo[:4096], "preview_url": False}}


def crear_botones(cuerpo, opciones):
    return {
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": cuerpo},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": clave, "title": titulo}}
                    for clave, titulo in opciones
                ]
            },
        },
    }


def mostrar_menu():
    return crear_botones(
        "¡Hola! Este recorrido usa mensajes reales de WhatsApp. Puedes probar cada tipo y volver escribiendo menú.",
        [
            ("iniciar", "Iniciar recorrido"),
            ("tipos", "Ver opciones"),
            ("resumen", "Mi resumen"),
        ],
    )


def mostrar_opciones():
    filas = [
        ("ubicacion", "Ubicación"),
        ("audio", "Nota de voz"),
        ("foto", "Foto"),
        ("video", "Video"),
        ("documento", "Documento"),
        ("enlace", "Botón con enlace"),
        ("mapa", "Recibir mapa"),
        ("plantilla", "Recibir plantilla"),
        ("flow", "WhatsApp Flows"),
        ("resumen", "Mi resumen"),
    ]
    return {
        "type": "interactive",
        "interactive": {
            "type": "list",
            "body": {"text": "Elige qué quieres probar. Escribe menú para regresar."},
            "action": {
                "button": "Elegir prueba",
                "sections": [
                    {
                        "title": "Pruebas de WhatsApp",
                        "rows": [
                            {"id": clave, "title": titulo} for clave, titulo in filas
                        ],
                    }
                ],
            },
        },
    }


def crear_solicitud_ubicacion():
    return {
        "type": "interactive",
        "interactive": {
            "type": "location_request_message",
            "body": {
                "text": "Paso 1: comparte tu ubicación con el botón. Guardaré las coordenadas y después probaremos una nota de voz."
            },
            "action": {"name": "send_location"},
        },
    }


def elegir_respuesta(seleccion, remitente, coleccion):
    if seleccion == "flow":
        try:
            return crear_flow_atencion()
        except ValueError:
            return crear_texto("El formulario todavía no está configurado.")
    if seleccion in {"iniciar", "ubicacion", "tecnico"}:
        return crear_solicitud_ubicacion()
    if seleccion in {"tipos", "pagos"}:
        return mostrar_opciones()
    indicaciones = {
        "audio": "Graba y envía una nota de voz. La transcribiré con Groq y te devolveré el texto.",
        "foto": "Adjunta una foto. Te devolveré la misma imagen para comprobar recepción y envío.",
        "video": "Adjunta un video. Te devolveré el mismo video para comprobar el reproductor.",
        "documento": "Adjunta un documento de prueba, por ejemplo un PDF. Te lo devolveré por WhatsApp.",
    }
    if seleccion in indicaciones:
        return crear_texto(indicaciones[seleccion])
    if seleccion in {"enlace", "medios"}:
        url = os.getenv("TEST_LINK_URL", "https://www.whatsapp.com/")
        if not url.startswith("https://"):
            return crear_texto(
                "Configura TEST_LINK_URL con una dirección HTTPS válida. Escribe opciones para continuar."
            )
        return {
            "type": "interactive",
            "interactive": {
                "type": "cta_url",
                "body": {
                    "text": "Abre el enlace y vuelve al chat. Luego escribe mapa para recibir un punto, o plantilla para probar una plantilla. El enlace no realiza pagos."
                },
                "action": {
                    "name": "cta_url",
                    "parameters": {"display_text": "Abrir enlace", "url": url},
                },
            },
        }
    if seleccion == "mapa":
        return {
            "type": "location",
            "location": {
                "latitude": -0.1807,
                "longitude": -78.4678,
                "name": "Punto de prueba en Quito",
                "address": "Punto de ejemplo. Escribe plantilla para continuar.",
            },
        }
    if seleccion == "plantilla":
        nombre = os.getenv("TEST_TEMPLATE_NAME")
        if not nombre:
            return crear_texto(
                "Para esta prueba configura TEST_TEMPLATE_NAME y TEST_TEMPLATE_LANGUAGE con una plantilla aprobada en tu cuenta de Meta. Después escribe plantilla. Escribe resumen para terminar."
            )
        try:
            parametros = json.loads(os.getenv("TEST_TEMPLATE_PARAMS", "[]"))
            if not isinstance(parametros, list) or not all(
                isinstance(parametro, str) for parametro in parametros
            ):
                raise ValueError()
        except (ValueError, TypeError):
            return crear_texto(
                "TEST_TEMPLATE_PARAMS debe ser una lista JSON de textos. Escribe menú para continuar."
            )
        plantilla = {
            "name": nombre,
            "language": {"code": os.getenv("TEST_TEMPLATE_LANGUAGE", "es")},
        }
        if parametros:
            plantilla["components"] = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": parametro} for parametro in parametros
                    ],
                }
            ]
        return {"type": "template", "template": plantilla}
    if seleccion == "resumen":
        consulta = [
            {"$match": {"from_number": remitente}},
            {"$group": {"_id": "$type", "total": {"$sum": 1}}},
        ]
        totales = sorted(
            coleccion.aggregate(consulta), key=lambda fila: str(fila["_id"])
        )
        return crear_texto(
            "Mensajes guardados de tu número (incluye pruebas anteriores):\n"
            + "\n".join(f"{fila['_id']}: {fila['total']}" for fila in totales)
            + "\nEscribe menú para reiniciar."
        )
    return mostrar_menu()


def leer_seleccion(mensaje):
    if mensaje.get("type") == "interactive":
        interaccion = mensaje.get("interactive", {})
        tipo = interaccion.get("type")
        if tipo in {"button_reply", "list_reply"}:
            return interaccion.get(tipo, {}).get("id", "")
        return ""
    if mensaje.get("type") == "button":
        return mensaje.get("button", {}).get("payload", "")
    cuerpo = mensaje.get("text", {}).get("body", "").strip().lower()
    return {"opciones": "tipos", "menú": "menu", "hola": "menu", "imagen": "foto"}.get(
        cuerpo, cuerpo
    )
