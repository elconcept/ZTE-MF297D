import asyncio
import hashlib
import os
from contextlib import asynccontextmanager
from datetime import datetime
from ipaddress import IPv4Address

import httpx
from dotenv import load_dotenv

load_dotenv(interpolate=False)


class RouterError(RuntimeError):
    pass


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest().upper()


class Router:
    def __init__(self):
        ip = IPv4Address(os.getenv("ZTE_IP") or os.getenv("ZTE_I", "192.168.0.1"))
        self.url = f"http://{ip}/"
        self.password = os.environ["PASSWORD"]
        self.lock = asyncio.Lock()

    @asynccontextmanager
    async def session(self):
        async with self.lock, httpx.AsyncClient(base_url=self.url, trust_env=False,
                headers={"Referer": self.url}, timeout=8) as client:
            session = Session(client)
            try:
                challenge = (await session.read("LD"))["LD"]
                result = await session.post("LOGIN", password=sha(sha(self.password) + challenge))
                if str(result.get("result")) != "0" or not client.cookies:
                    raise RouterError("Router odrzucił logowanie.")
                try:
                    yield session
                finally:
                    try:
                        await session.command("LOGOUT")
                    except (httpx.HTTPError, KeyError, ValueError, RouterError):
                        pass  # Preserve the result of the completed operation.
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                raise RouterError("Brak poprawnej odpowiedzi modemu. Po zapisie sprawdź stan przed ponowieniem.") from exc


class Session:
    def __init__(self, client):
        self.client = client

    async def read(self, cmd, **params):
        response = await self.client.get("goform/goform_get_cmd_process",
            params=dict(isTest="false", cmd=cmd, **params))
        response.raise_for_status()
        return response.json()

    async def post(self, name, **params):
        response = await self.client.post("goform/goform_set_cmd_process",
            data=dict(isTest="false", goformId=name, **params))
        response.raise_for_status()
        return response.json()

    async def command(self, name, **params):
        v = await self.read("wa_inner_version,cr_version,RD", multi_data=1)
        ad = sha(sha(v["wa_inner_version"] + v["cr_version"]) + v["RD"])
        result = await self.post(name, AD=ad, **params)
        if result.get("result") != "success":
            raise RouterError(f"Router odrzucił {name}.")

    async def complete_sms(self, operation):
        for _ in range(30):
            await asyncio.sleep(1)
            data = await self.read("sms_cmd_status_info", sms_cmd=operation)
            status = str(data.get("sms_cmd_status_result"))
            if status == "3":
                return {"status": "success"}
            if status == "2":
                raise RouterError("Modem zgłosił błąd operacji SMS.")
        raise RouterError("Wynik nieznany. Sprawdź skrzynkę przed ponowieniem.")

    async def send(self, number, message, *, encoding=None):
        now = datetime.now().astimezone()
        timestamp = now.strftime("%y;%m;%d;%H;%M;%S;") + format(int(now.utcoffset().total_seconds()/3600), "+d")
        await self.command("SEND_SMS", Number=number, sms_time=timestamp,
            MessageBody=message.encode("utf-16-be").hex().upper(), ID="-1",
            encode_type=encoding or ("GSM7_default" if message.isascii() and all(c.isalnum() or c in " .,?!-" for c in message) else "UNICODE"))
        return await self.complete_sms(4)

