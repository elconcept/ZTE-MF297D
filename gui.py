from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from mailer import MailError
from app import forwarding_status, set_forwarding, delete_sms, list_sms, router_error, send_sms
from router import RouterError

gui = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
gui.add_exception_handler(RouterError, router_error)
gui.add_exception_handler(MailError, router_error)
gui.get("/forwarding")(forwarding_status)
gui.put("/forwarding")(set_forwarding)
gui.get("/sms")(list_sms)
gui.post("/sms")(send_sms)
gui.delete("/sms/{message_id}")(delete_sms)


@gui.get("/")
async def inbox():
    return FileResponse(Path(__file__).with_name("inbox.html"))
