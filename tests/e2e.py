"""Exercise both listeners in the running CI image. No external delivery."""
import time

import httpx

gui = "http://127.0.0.1:38473"
api = "http://127.0.0.1:37841"
headers = {"Authorization": "Bearer ci-token", "Accept": "application/json, text/event-stream"}
for attempt in range(60):
    try:
        if httpx.get(gui).status_code == 200:
            break
    except httpx.TransportError:
        pass
    time.sleep(0.5)
else:
    raise RuntimeError("GUI did not start")

assert httpx.get(api + "/sms.do").status_code == 401
contact = {"name": "Kontakt CI", "number": "123456789", "nickname": "Odbiorca", "email": "ci@example.org"}
created = httpx.post(gui + "/contacts", json=contact)
created.raise_for_status()
entry = created.json()
assert entry["number"] == "+48123456789"
for key in [str(entry["id"]), contact["name"], "Odbior", contact["email"], contact["number"]]:
    assert httpx.get(gui + "/contacts/resolve", params={"value": key}).json()["number"] == "+48123456789"
    result = httpx.post(api + "/sms.do", headers=headers, data={
        "to": key, "message": "Test", "format": "json", "test": "1"
    }).json()
    assert result["list"][0]["number"] == "48123456789", result
for method, params in [
    ("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "ci", "version": "1"}}),
    ("tools/list", {}),
]:
    result = httpx.post(api + "/mcp", headers=headers, json={
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params
    }).json()["result"]
assert {tool["name"] for tool in result["tools"]} == {"send_sms", "send_email"}
assert httpx.delete(f"{gui}/contacts/{entry['id']}").status_code == 200
print("E2E OK")
