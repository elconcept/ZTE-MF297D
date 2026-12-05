import asyncio
import os
import re
import secrets
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator
from starlette.responses import JSONResponse

from forwarding import Forwarder, Settings
from mailer import Mail, MailError, deliver
from router import Router, RouterError
from addressbook import default_phone, normalize
from smsapi_adapter import routes as smsapi_routes

router = Router()
token = os.environ["API_TOKEN"].encode("ascii")
if not token or not router.password:
    raise ValueError("Ustaw API_TOKEN i PASSWORD.")

mcp = FastMCP("ZTE MF297D", host="0.0.0.0", stateless_http=True, json_response=True)
http_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        forwarder.initialize()
        worker = asyncio.create_task(forwarder.run())
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


api = FastAPI(title="ZTE MF297D", lifespan=lifespan, docs_url=None, redoc_url=None)


@api.exception_handler(MailError)
@api.exception_handler(RouterError)
async def router_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


class SMS(BaseModel):
    message: Annotated[str, Field(min_length=1, max_length=160)]
    number: str | None = None

    @field_validator("number")
    @classmethod
    def validate_number(cls, value):
        if value is None:
            return None
        number = normalize(value)
        if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
            raise ValueError("Podaj dziewięć cyfr lub numer międzynarodowy z +.")
        return number


@api.post("/sms")
@mcp.tool()
async def send_sms(sms: SMS) -> dict:
    """Wyślij SMS. Wymagana treść, opcjonalny numer. Domyślnie do Tomka."""
    number = sms.number or default_phone()
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
        raise RouterError("Ustaw SMS_DEFAULT_TO lub podaj numer odbiorcy.")
    async with router.session() as session:
        return await session.send(number, sms.message)


@api.get("/sms")
async def list_sms(page: Annotated[int, Field(ge=0)] = 0,
                   limit: Annotated[int, Field(ge=1, le=500)] = 50,
                   store: Annotated[int, Field(ge=0, le=1)] = 1) -> dict:
    """Odczytaj stronę wiadomości z pamięci modemu (1) lub SIM (0)."""
    async with router.session() as session:
        data = await session.read("sms_data_total", page=0, data_per_page=500,
                                  mem_store=store, tags=10, order_by="order by id desc")
        start = page * limit
        data["messages"] = data["messages"][start:start + limit]
        for item in data["messages"]:
            raw = item.get("content", "")
            try:
                item["text"] = bytes.fromhex(raw).decode("utf-16-be")
            except (UnicodeError, ValueError):
                item["text"] = None
        return data


@api.delete("/sms/{message_id}")
async def delete_sms(message_id: Annotated[int, Field(ge=0)]) -> dict:
    """Usuń jedną wiadomość o wskazanym identyfikatorze."""
    async with router.session() as session:
        await session.command("DELETE_SMS", msg_id=f"{message_id};")
        return await session.complete_sms(6)


@api.get("/sms/capacity")
async def sms_capacity() -> dict:
    """Odczytaj liczniki SMS i pojemność pamięci."""
    async with router.session() as session:
        return await session.read("sms_capacity_info")


@api.get("/status")
async def modem_status() -> dict:
    """Odczytaj wersję firmware, stan LTE oraz RSRP."""
    async with router.session() as session:
        return await session.read("wa_inner_version,cr_version,network_type,ppp_status,lte_rsrp", multi_data=1)


forwarder = Forwarder(list_sms)


@api.get("/forwarding")
async def forwarding_status():
    return forwarder.status()


@api.put("/forwarding")
async def set_forwarding(config: Settings):
    return await forwarder.configure(config)


@api.post("/emails")
@mcp.tool()
async def send_email(mail: Mail) -> dict:
    """Wyślij e-mail tekstowy przez Resend."""
    return await deliver(mail)


api.include_router(smsapi_routes(router))
api.router.routes.extend(http_app.routes)
api.router.routes.extend(mcp.sse_app().routes)


async def app(scope, receive, send):
    if scope["type"] == "http":
        values = [v for k, v in scope["headers"] if k == b"authorization"]
        scheme, _, supplied = values[0].partition(b" ") if len(values) == 1 else (b"", b"", b"")
        if scheme.lower() != b"bearer" or not secrets.compare_digest(supplied, token):
            response = JSONResponse({"detail": "Wymagany token Bearer."}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
    await api(scope, receive, send)


