import os
import re
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from router import Router, RouterError

router = Router()
token = os.environ["API_TOKEN"].encode("ascii")
if not token or not router.password:
    raise ValueError("Ustaw API_TOKEN i PASSWORD.")

mcp = FastMCP("ZTE MF297D", host="0.0.0.0", stateless_http=True, json_response=True)
http_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


api = FastAPI(title="ZTE MF297D", lifespan=lifespan, docs_url=None, redoc_url=None)


@api.exception_handler(RouterError)
async def router_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


class SMS(BaseModel):
    message: Annotated[str, Field(min_length=1, max_length=160)]
    number: Annotated[str, Field(pattern=r"^\+[1-9][0-9]{6,14}$")] | None = None


@api.post("/sms")
@mcp.tool()
async def send_sms(sms: SMS) -> dict:
    """Wyślij SMS. Pominięcie numeru wybiera TEL_NUMBER."""
    number = sms.number or os.getenv("TEL_NUMBER") or os.getenv("TEL_NUMER", "")
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
        raise RouterError("Ustaw domyślny numer w formacie E.164 lub podaj number.")
    async with router.session() as session:
        return await session.send(number, sms.message)


@api.get("/sms")
@mcp.tool()
async def list_sms(page: Annotated[int, Field(ge=0)] = 0,
                   limit: Annotated[int, Field(ge=1, le=500)] = 50,
                   store: Annotated[int, Field(ge=0, le=1)] = 1) -> dict:
    """Odczytaj stronę wiadomości z pamięci modemu (1) lub SIM (0)."""
    async with router.session() as session:
        data = await session.read("sms_data_total", page=page, data_per_page=limit,
                                  mem_store=store, tags=10, order_by="order by id desc")
        for item in data["messages"]:
            raw = item.get("content", "")
            try:
                item["text"] = bytes.fromhex(raw).decode("utf-16-be")
            except (UnicodeError, ValueError):
                item["text"] = None
        return data


@api.delete("/sms/{message_id}")
@mcp.tool()
async def delete_sms(message_id: Annotated[int, Field(ge=0)]) -> dict:
    """Usuń jedną wiadomość o wskazanym identyfikatorze."""
    async with router.session() as session:
        await session.command("DELETE_SMS", msg_id=f"{message_id};")
        return await session.complete_sms(6)


@api.get("/sms/capacity")
@mcp.tool()
async def sms_capacity() -> dict:
    """Odczytaj liczniki SMS i pojemność pamięci."""
    async with router.session() as session:
        return await session.read("sms_capacity_info")


@api.get("/status")
@mcp.tool()
async def modem_status() -> dict:
    """Odczytaj wersję firmware, stan LTE oraz RSRP."""
    async with router.session() as session:
        return await session.read("wa_inner_version,cr_version,network_type,ppp_status,lte_rsrp", multi_data=1)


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


