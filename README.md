# Bot Happy para WhatsApp

Este proyecto es un prototipo de integración con WhatsApp Cloud API para la práctica de Happy Pay. Recibe los eventos de Meta en `/webhook`, responde en el chat y guarda un registro por mensaje en MongoDB.

El recorrido sirve para probar y reutilizar el código de mensajes, botones, listas, ubicaciones, notas de voz, archivos y plantillas. La consulta de cuotas o saldos de clientes queda para una siguiente etapa que requiere integrar los datos y las reglas de negocio de Happy Pay.

## Configuración

1. Usa la guía de Meta para obtener las credenciales y los identificadores de WhatsApp.
2. Completa las variables con los nombres de [`.env.example`](.env.example). Si ejecutas el bot en tu equipo, crea un archivo `.env` en la raíz del proyecto. Si lo despliegas en Render, agrega las variables en la configuración del servicio y usa el Dockerfile del proyecto.
3. Configura MongoDB con `MONGODB_URI` y `MONGODB_DB_NAME`. Para probar las notas de voz, agrega `GROQ_API_KEY`. Docker incluye FFmpeg. Si arrancas con Python, instala FFmpeg en tu equipo.
4. En Meta, registra la URL HTTPS del servicio terminada en `/webhook`, usa el mismo `VERIFY_TOKEN` y suscribe el evento `messages`. Si usas un número de prueba de Meta, agrega tu teléfono como destinatario autorizado.

Para iniciar el servicio en tu equipo con Docker, ejecuta `docker compose up --build`. MongoDB debe estar disponible desde el contenedor.

## Prueba en WhatsApp

1. Escribe **hola** y pulsa **Iniciar recorrido**.
2. Comparte tu ubicación. El bot guarda las coordenadas y devuelve un enlace a Google Maps.
3. Envía una nota de voz. El bot devuelve la transcripción y elimina el audio temporal.
4. Envía una foto, un video y un documento. El bot devuelve cada archivo por su identificador de WhatsApp.
5. Escribe **enlace** para abrir una URL, **mapa** para recibir una ubicación de prueba o **plantilla** para probar una plantilla aprobada en Meta.
6. Escribe **resumen** para ver cuántos mensajes de cada tipo se han guardado de tu número.

Puedes escribir **menú** u **opciones** en cualquier momento. Para cambiar la URL del botón, configura `TEST_LINK_URL`. Para probar una plantilla, completa `TEST_TEMPLATE_NAME` y `TEST_TEMPLATE_LANGUAGE`. En `TEST_TEMPLATE_PARAMS`, usa una lista JSON con los valores de texto del cuerpo en el orden de la plantilla, o `[]` si no tiene parámetros.

## Dónde está el código

| Archivo | Qué hace |
| --- | --- |
| [`main.py`](app/main.py) | Verifica y recibe los eventos de Meta. |
| [`recepcion.py`](app/recepcion.py) | Procesa cada mensaje, lo guarda y coordina la respuesta. |
| [`flujo.py`](app/flujo.py) | Define el menú, las opciones y las respuestas del recorrido. |
| [`mensajeria.py`](app/mensajeria.py) y [`transcripcion.py`](app/transcripcion.py) | Envían mensajes a WhatsApp y convierten las notas de voz a texto. |
| [`base_de_datos.py`](app/base_de_datos.py) y [`trazabilidad.py`](app/trazabilidad.py) | Conectan con MongoDB y registran lo que ocurre con cada mensaje. |

Para ejecutar las pruebas automatizadas:

```sh
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
