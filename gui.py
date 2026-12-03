import os
import re
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import delete_sms, forwarding_status, list_sms, router, router_error, set_forwarding
from mailer import MailError
from router import RouterError

gui = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
gui.add_exception_handler(RouterError, router_error)
gui.add_exception_handler(MailError, router_error)
gui.get("/forwarding")(forwarding_status)
gui.put("/forwarding")(set_forwarding)
gui.get("/sms")(list_sms)
gui.delete("/sms/{message_id}")(delete_sms)


@gui.get("/contacts")
async def contacts():
    return [
        {"name": "Natalia Czaplińska", "number": os.getenv("TEL_NATALIA") or ""},
        {"name": "Tomek Kaczmarczyk", "number": os.getenv("TEL_TOMEK") or ""},
        {"name": "Tomek Kaczmarczyk Firmowy", "number": os.getenv("TEL_TOMEK_FIRMOWY")
         or os.getenv("TEL_NUMBER") or os.getenv("TEL_NUMER") or ""},
    ]


class ChatSMS(BaseModel):
    message: Annotated[str, Field(min_length=1, max_length=160)]
    number: str | None = None
    confirmed: bool = False


@gui.post("/sms")
async def chat_send(sms: ChatSMS):
    raw = sms.number if sms.number is not None else os.getenv("TEL_NUMBER") or os.getenv("TEL_NUMER", "")
    number = re.sub(r"[\s().-]", "", raw)
    if not number:
        raise HTTPException(422, "Wpisz numer odbiorcy.")
    if re.fullmatch(r"[0-9]{9}", number):
        number = "+48" + number
    if not re.fullmatch(r"\+48[0-9]{9}", number) and not sms.confirmed:
        raise HTTPException(409, {"confirm_number": number})
    async with router.session() as session:
        return await session.send(number, sms.message)


@gui.get("/")
async def inbox():
    return FileResponse(Path(__file__).with_name("inbox.html"))
