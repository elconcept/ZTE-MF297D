# ZTE MF297D — SMS przez REST i MCP

Serwis w Pythonie udostępnia pięć operacji panelu ZTE przez REST, MCP Streamable HTTP i MCP SSE. Host lub kontener musi mieć trasę do panelu routera. Na polskim firmware MF297D sprawdzono wysłanie wiadomości, odczyt jej treści i usunięcie konkretnego wpisu.

## Uruchomienie

Skopiuj `.env.example` do `.env` i uzupełnij wartości. `ZTE_IP` oznacza adres IPv4 panelu, `PASSWORD` jego hasło administratora, `TEL_NUMBER` domyślny numer odbiorcy w formacie E.164, a `API_TOKEN` wspólny token klientów REST i MCP. Wrapper akceptuje także pisownię `ZTE_I` i `TEL_NUMER`. Kontener otrzymuje konfigurację przy uruchomieniu. Dane logowania do Docker Hub są potrzebne tylko w GitHub Actions.

```sh
docker run -d --name zte-mf297d --restart unless-stopped \
  --env-file .env -p 127.0.0.1:8000:8000 \
  "${LOGIN_DOCKERHUB}/zte-mf297d:latest"
```

W powłoce ustaw `LOGIN_DOCKERHUB` na nazwę konta publikującego obraz. Adres nasłuchu po stronie hosta można zmienić w opcji `-p`. Uruchom jedną instancję z jednym procesem roboczym, ponieważ modem współdzieli status operacji SMS. Lokalnie wystarczy Python 3.12, `pip install -r requirements.txt` i `uvicorn app:app` w katalogu zawierającym `.env`.

## Jak wywołać API

W przykładach używamy powłoki z `curl`. Ustaw `API_TOKEN` na wartość z konfiguracji serwera, a następnie:

```sh
BASE=http://127.0.0.1:8000
AUTH="Authorization: Bearer ${API_TOKEN}"
```

Każde żądanie, również pobranie schematu i otwarcie strumienia SSE, wymaga nagłówka `Authorization: Bearer <API_TOKEN>`. REST zwraca JSON. Dane identyfikacyjne, daty i liczniki pochodzące z firmware mogą mieć postać ciągów znaków. Poniższe wartości w przykładach są ilustracyjne.

| Operacja | REST | MCP |
|---|---|---|
| Wyślij SMS | `POST /sms` | `send_sms` |
| Odczytaj stronę wiadomości | `GET /sms` | `list_sms` |
| Usuń pojedynczą wiadomość | `DELETE /sms/{message_id}` | `delete_sms` |
| Sprawdź pamięć wiadomości | `GET /sms/capacity` | `sms_capacity` |
| Odczytaj stan modemu | `GET /status` | `modem_status` |

### POST /sms · send_sms

Wysyła wiadomość z karty SIM modemu. REST przyjmuje obiekt JSON w treści żądania. W MCP ten sam obiekt jest wartością wymaganego argumentu `sms`.

| Pole | Typ | Wymagane | Reguła |
|---|---|---|---|
| `message` | string | tak | 1–160 znaków. Długość rozliczanego segmentu SMS zależy od kodowania. |
| `number` | string lub null | nie | Znak `+` i 7–15 cyfr, pierwsza od 1 do 9. Pominięcie lub `null` wybiera `TEL_NUMBER`. |

```sh
curl -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"message":"Test z ZTE"}' "$BASE/sms"
```

**MCP** `{"name":"send_sms","arguments":{"sms":{"message":"Test z ZTE","number":"+48123456789"}}}`

**Wynik REST 200** `{"status":"success"}`. Modem zakończył wysyłkę. Potwierdzenie odbioru przez telefon jest odrębnym zdarzeniem. Ponowienie wywołania może wysłać drugą wiadomość.

### GET /sms · list_sms

Parametry REST są w query string. MCP przyjmuje te same pola bezpośrednio w `arguments`. Wszystkie są opcjonalne.

| Pole | Typ | Domyślnie | Znaczenie |
|---|---|---:|---|
| `page` | integer ≥ 0 | 0 | Indeks strony, od zera. |
| `limit` | integer 1–500 | 50 | Liczba wpisów żądanych od firmware na stronę. |
| `store` | integer 0 lub 1 | 1 | 1 wybiera pamięć modemu, 0 pamięć SIM. |

```sh
curl -H "$AUTH" "$BASE/sms?page=0&limit=10&store=1"
```

**MCP** `{"name":"list_sms","arguments":{"page":0,"limit":10,"store":1}}`

**Wynik REST 200** zawiera tablicę `messages`. Pusta strona ma postać `{"messages":[]}`.

```json
{"messages":[{"id":"18","number":"+48123456789","content":"0054006500730074","text":"Test","tag":"2","date":"26,12,03,12,00,00,+1","draft_group_id":""}]}
```

Do usuwania użyj `id`. Pole `number` identyfikuje drugą stronę korespondencji. Wrapper dekoduje szesnastkowe `content` jako UTF-16BE do pola `text`. Błąd dekodowania daje `text: null`; oryginalna treść pozostaje w `content`. Pola `date` (czas), `tag` (oznaczenie wpisu) i `draft_group_id` (grupa szkicu) mają format firmware.

### DELETE /sms/{message_id} · delete_sms

Wymagany parametr ścieżki `message_id` jest liczbą całkowitą ≥ 0. W MCP podaj go jako liczbę JSON. Wybierz ID z aktualnej listy. Operacja usuwa wskazany wpis z modemu.

```sh
# Ustaw MESSAGE_ID na identyfikator wpisu przeznaczonego do usunięcia.
curl -X DELETE -H "$AUTH" "$BASE/sms/${MESSAGE_ID}"
```

**MCP** `{"name":"delete_sms","arguments":{"message_id":18}}`

**Wynik REST 200** `{"status":"success"}`. Aby potwierdzić stan skrzynki, pobierz ponownie listę wiadomości.

### GET /sms/capacity · sms_capacity

Bez parametrów. Zwraca pojemność i wykorzystanie obu pamięci. Prefiks `sms_nv_` oznacza pamięć modemu, a `sms_sim_` pamięć SIM. W każdej grupie `total` to pojemność, `rev_total` to liczba odebranych, `send_total` wysłanych, a `draftbox_total` szkiców. Przed obliczaniem sum zamień wartości na liczby.

```sh
curl -H "$AUTH" "$BASE/sms/capacity"
```

**MCP** `{"name":"sms_capacity","arguments":{}}`

**Przykład wyniku REST 200**

```json
{"sms_nv_total":"100","sms_nv_rev_total":"14","sms_nv_send_total":"2","sms_nv_draftbox_total":"1","sms_sim_total":"25","sms_sim_rev_total":"0","sms_sim_send_total":"0","sms_sim_draftbox_total":"0"}
```

### GET /status · modem_status

Bez parametrów. Zwraca identyfikatory oprogramowania (`wa_inner_version`, `cr_version`), technologię radiową (`network_type`), stan sesji danych (`ppp_status`) i moc sygnału referencyjnego LTE w dBm (`lte_rsrp`).

```sh
curl -H "$AUTH" "$BASE/status"
```

**MCP** `{"name":"modem_status","arguments":{}}`

**Przykład wyniku REST 200**

```json
{"wa_inner_version":"BD_TMOPLMF297DMODV1.0.0B05 [Feb 24 2023 17:53:52]","cr_version":"CR_STDPLMF297DV1.0.0B10","network_type":"LTE_A","ppp_status":"ipv4_ipv6_connected","lte_rsrp":"-116"}
```

### GET /openapi.json

Pobierz opis OpenAPI do importu w kliencie REST. Odpowiedź 200 zawiera dokument JSON z `paths` i `components.schemas`. Bearer jest sprawdzany przez wspólną warstwę ASGI, więc po imporcie skonfiguruj go ręcznie. Referencję dla transportów MCP znajdziesz poniżej.

```sh
curl -H "$AUTH" "$BASE/openapi.json" -o openapi.json
```

### Błędy REST

| HTTP | Kiedy | Kształt odpowiedzi |
|---|---|---|
| 401 | Brak pojedynczego poprawnego nagłówka Bearer | `{"detail":"Wymagany token Bearer."}` oraz nagłówek `WWW-Authenticate: Bearer`. |
| 422 | Niewłaściwe dane wejściowe, np. `limit=0`, ujemne ID albo pusty tekst SMS | Tablica `detail`. Każdy wpis wskazuje miejsce błędu w `loc`, opis w `msg` i typ w `type`. |
| 502 | Błąd komunikacji, logowania lub polecenia, brak potwierdzenia zakończenia operacji albo błędny domyślny numer odbiorcy | Obiekt z komunikatem w polu `detail`, np. `{"detail":"Modem zgłosił błąd operacji SMS."}`. |

Po utracie połączenia podczas wysyłki lub usuwania wynik może być nieznany. Przed ponowieniem sprawdź zawartość skrzynki.

## MCP przez Streamable HTTP i SSE

W obu transportach klient wykonuje kolejno `initialize`, powiadomienie `notifications/initialized`, a następnie `tools/list` lub `tools/call`. Przykłady **MCP** przy operacjach powyżej są kompletną wartością pola `params` dla `tools/call`.

| Transport | Endpoint | Zachowanie |
|---|---|---|
| Streamable HTTP | `POST /mcp` | JSON-RPC w treści żądania, odpowiedź JSON. Tryb bezstanowy. Ustaw `Content-Type: application/json` i `Accept: application/json, text/event-stream`. Po inicjalizacji wysyłaj wynegocjowaną wersję w `MCP-Protocol-Version`. |
| Starszy transport SSE | `GET /sse` | Otwórz strumień z `Accept: text/event-stream`. Pierwsze zdarzenie `endpoint` wskazuje adres wysyłania komunikatów tej sesji. |
| Starszy transport SSE | `POST /messages/?session_id=…` | Użyj dokładnego adresu ze zdarzenia `endpoint`, tego samego tokenu i treści JSON-RPC. HTTP 202 oznacza przyjęcie komunikatu. Odpowiedź na żądanie odczytaj ze zdarzenia `message` na otwartym strumieniu. |

### Przykład sesji Streamable HTTP

Poniższy przykład odczytuje stan modemu bez zmiany jego ustawień. Jeżeli odpowiedź na `initialize` wskaże inną wersję protokołu, ustaw `VERSION` na wartość zwróconą w `result.protocolVersion`.

```sh
VERSION=2025-11-25
rpc() {
  curl -sS -H "$AUTH" -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' \
    -H "MCP-Protocol-Version: $VERSION" --data "$1" "$BASE/mcp"
}
rpc '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"zte-cli","version":"1"}}}'
rpc '{"jsonrpc":"2.0","method":"notifications/initialized"}'
rpc '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
rpc '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"modem_status","arguments":{}}}'
```

`tools/list` zwraca nazwy i schematy wejścia w `result.tools[].inputSchema`. Przy `tools/call` odczytaj `result.isError` i bloki `result.content`. Wynik operacji jest dostępny jako tekst JSON w bloku typu `text`. Przy błędzie narzędzia `isError` może być prawdziwe mimo HTTP 200. Błąd samego protokołu ma pole `error` w kopercie JSON-RPC.

## Komunikacja z routerem

Wrapper używa `/goform/goform_get_cmd_process` do odczytu i `/goform/goform_set_cmd_process` do poleceń. Każda operacja otwiera sesję przez `LD` i `LOGIN`, korzysta z ciasteczka panelu i kończy sesję przez `LOGOUT`. Polecenia korzystają z parametru `AD` wyliczonego z wersji firmware i `RD`. Skrzynkę obsługują `sms_data_total`, `SEND_SMS`, `DELETE_SMS` i `sms_capacity_info`. Po zapisie wrapper sprawdza `sms_cmd_status_info` (operacja 4 dla wysyłki, 6 dla usunięcia). Kod 3 oznacza wykonanie przez modem. Potwierdzenie doręczenia wymaga osobnego źródła. Przy błędzie komunikacji REST zwraca 502. Po przerwaniu żądania zapisu sprawdź skrzynkę przed ponowieniem.

## Publikacja

Push do `main` lub ręczne uruchomienie workflow **Docker Hub** publikuje obraz Linux amd64 jako `LOGIN_DOCKERHUB/zte-mf297d` z tagami `latest` i pełnym SHA commitu. Workflow używa sekretów `LOGIN_DOCKERHUB` oraz `PAT_DOCKERHUB_TOKEN`. Konfigurację modemu i token API podaje operator hosta w pliku `.env`.

Materiały porównawcze: [routerapi.sh](https://github.com/benniven/ZTE-MF297D-API/blob/main/routerapi.sh), [wariant Nordic1](https://github.com/satyamisme/ZTE-MF297D_Nordic1_B0X-WPA3/blob/main/README.md), [dokumentacja API ZTE](https://github.com/wijayamin/zte-modem-api-docs).
