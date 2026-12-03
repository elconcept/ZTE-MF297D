import socket
from contextlib import ExitStack

import uvicorn

from app import app
from gui import gui

API_PORT = 37841
GUI_PORT = 38473


async def service(scope, receive, send):
    target = gui if scope["type"] == "http" and scope["server"][1] == GUI_PORT else app
    await target(scope, receive, send)


if __name__ == "__main__":
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.create_server(("0.0.0.0", port)))
                   for port in (API_PORT, GUI_PORT)]
        uvicorn.Server(uvicorn.Config(service, lifespan="on")).run(sockets=sockets)
