import os
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, field_validator

from addressbook import resolve

Address = Annotated[str, Field(max_length=254, pattern=r"^[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+$")]


class Mail(BaseModel):
    to: Address = Field(default_factory=lambda: os.getenv("EMAIL_DEFAULT_TO", ""), validate_default=True)
    subject: Annotated[str, Field(min_length=1, max_length=250)]
    text: Annotated[str, Field(min_length=1, max_length=100000)]

    @field_validator("to", mode="before", json_schema_input_type=str | int)
    @classmethod
    def resolve_to(cls, value):
        return resolve(value, "email")


class MailError(RuntimeError):
    pass


def require_mail():
    if not os.getenv("RESEND_API_KEY"):
        raise MailError("Ustaw RESEND_API_KEY.")


async def deliver(mail: Mail, key: str | None = None):
    require_mail()
    headers = {"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"}
    if key:
        headers["Idempotency-Key"] = key
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post("https://api.resend.com/emails", headers=headers,
                json={"from": (os.getenv("RESEND_FROM") or "modem@xlap.pl"), **mail.model_dump()})
            response.raise_for_status()
            return {"id": response.json()["id"]}
    except httpx.HTTPStatusError as exc:
        raise MailError(f"Resend zwrócił HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise MailError("Brak potwierdzenia z Resend.") from exc
