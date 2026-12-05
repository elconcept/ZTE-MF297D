import re
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from addressbook import (
    Contact,
    contacts_config,
    default_phone,
    normalize,
    remove_contact,
    resolve,
    save_contact,
)
from app import (
    delete_sms,
    forwarding_status,
    list_sms,
    router,
    router_error,
    set_forwarding,
)
from mailer import MailError
from router import RouterError

gui = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
gui.add_exception_handler(RouterError, router_error)
gui.add_exception_handler(MailError, router_error)
gui.get("/forwarding")(forwarding_status)
gui.put("/forwarding")(set_forwarding)
gui.get("/sms")(list_sms)
gui.delete("/sms/{message_id}")(delete_sms)


@gui.get("/preferences")
async def preferences():
    return {"default_number": default_phone()}


@gui.get("/contacts")
async def contacts():
    return contacts_config()


class ChatSMS(BaseModel):
    message: Annotated[str, Field(min_length=1, max_length=160)]
    number: str | None = None
    confirmed: bool = False


@gui.get("/contacts/resolve")
def chat_recipient(value: str):
    try:
        return {"number": resolve(value, "number")}
    except ValueError as exc:
        number = normalize(value)
        if re.fullmatch(r"\+?[0-9*#]+", number) and str(exc).startswith("Nie znaleziono"):
            return {"number": number}
        raise HTTPException(422, str(exc)) from exc


@gui.post("/sms")
async def chat_send(sms: ChatSMS):
    number = chat_recipient(sms.number)["number"] if sms.number is not None else default_phone()
    if not number:
        raise HTTPException(422, "Wpisz numer odbiorcy.")
    if not re.fullmatch(r"\+48[0-9]{9}", number) and not sms.confirmed:
        raise HTTPException(409, {"confirm_number": number})
    async with router.session() as session:
        return await session.send(number, sms.message)


@gui.get("/")
async def inbox():
    return FileResponse(Path(__file__).with_name("inbox.html"))

@gui.post("/contacts", status_code=201)
def add_contact(contact: Contact):
    return save_contact(contact)


@gui.put("/contacts/{contact_id}")
def edit_contact(contact_id: int, contact: Contact):
    return save_contact(contact, contact_id)


@gui.delete("/contacts/{contact_id}")
def delete_contact(contact_id: int):
    return remove_contact(contact_id)

gui.mount("/assets", StaticFiles(directory=Path(__file__).with_name("assets")), name="assets")
