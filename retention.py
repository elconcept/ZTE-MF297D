import asyncio
import logging
from datetime import datetime, timedelta, timezone

from router import RouterError


def message_time(message):
    parts = message["date"].replace(";", ",").split(",")
    yy, month, day, hour, minute, second, offset = map(int, parts)
    return (datetime(2000 + yy, month, day, hour, minute, second,
                     tzinfo=timezone(timedelta(hours=offset))), int(message["id"]))


async def trim(session):
    counts = await session.read("sms_capacity_info")
    for store, prefix in ((1, "sms_nv_"), (0, "sms_sim_")):
        capacity = int(counts[prefix + "total"])
        used = sum(int(counts[prefix + key]) for key in ("rev_total", "send_total", "draftbox_total"))
        if capacity <= 10 or used < capacity - 10:
            continue
        data = await session.read("sms_data_total", page=0, data_per_page=capacity,
                                  mem_store=store, tags=10, order_by="order by id asc")
        messages = data["messages"]
        if len(messages) != used:
            continue
        oldest = min(messages, key=message_time)
        await session.command("DELETE_SMS", msg_id=f"{int(oldest['id'])};")
        await session.complete_sms(6)


async def maintain_capacity(router):
    while True:
        try:
            async with router.session() as session:
                await trim(session)
        except (RouterError, KeyError, TypeError, ValueError) as exc:
            logging.getLogger(__name__).warning("Nie udało się sprawdzić pojemności SMS: %s", exc)
        await asyncio.sleep(30)
