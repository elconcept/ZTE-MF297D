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

## REST i narzędzia MCP

Każde żądanie wymaga nagłówka `Authorization: Bearer <API_TOKEN>`. Brak lub błędny token daje HTTP 401. Schemat REST jest dostępny przez `GET /openapi.json`.

| REST | Narzędzie MCP | Parametry i wynik |
|---|---|---|
| POST /sms | send_sms | JSON z polem `message` (1–160 znaków) i opcjonalnym `number` w formacie E.164. W MCP przekaż ten obiekt jako argument `sms`. Sukces zwraca `{"status":"success"}`. Długi tekst Unicode może zająć kilka segmentów SMS. |
| GET /sms | list_sms | Parametry zapytania `page` od 0, `limit` od 1 do 500 i `store` (domyślnie 1, pamięć urządzenia). Wynik zawiera tablicę `messages` z polami modemu, w tym `id`, `number`, `date`, `tag`, surowym `content` i zdekodowanym `text`. |
| DELETE /sms/{message_id} | delete_sms | Usuwa wpis o identyfikatorze z listy. Zwraca końcowy status operacji modemu. |
| GET /sms/capacity | sms_capacity | Zwraca liczniki zajętości i pojemności pamięci SMS zgłaszane przez modem. |
| GET /status | modem_status | Zwraca wersje oprogramowania, typ sieci, stan połączenia i RSRP. |

Przykłady dla powłoki z ustawioną zmienną `API_TOKEN`:

```sh
curl -H "Authorization: Bearer $API_TOKEN" http://localhost:8000/status
curl -H "Authorization: Bearer $API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"Test z ZTE"}' http://localhost:8000/sms
curl -H "Authorization: Bearer $API_TOKEN" 'http://localhost:8000/sms?page=0&limit=10'
curl -X DELETE -H "Authorization: Bearer $API_TOKEN" "http://localhost:8000/sms/${MESSAGE_ID}"
```

MCP Streamable HTTP działa pod `/mcp`. Dla starszych klientów transport SSE otwiera `GET /sse` i wskazuje klientowi adres `POST /messages/?session_id=…`. Klient przesyła ten sam nagłówek Bearer w obu kierowanych do serwera żądaniach. Narzędzia i ich schematy zwraca `tools/list`.

## Komunikacja z routerem

Wrapper używa `/goform/goform_get_cmd_process` do odczytu i `/goform/goform_set_cmd_process` do poleceń. Każda operacja otwiera sesję przez `LD` i `LOGIN`, korzysta z ciasteczka panelu i kończy sesję przez `LOGOUT`. Polecenia korzystają z parametru `AD` wyliczonego z wersji firmware i `RD`. Skrzynkę obsługują `sms_data_total`, `SEND_SMS`, `DELETE_SMS` i `sms_capacity_info`. Po zapisie wrapper sprawdza `sms_cmd_status_info` (operacja 4 dla wysyłki, 6 dla usunięcia). Kod 3 oznacza wykonanie przez modem. Potwierdzenie doręczenia wymaga osobnego źródła. Przy błędzie komunikacji REST zwraca 502. Po przerwaniu żądania zapisu sprawdź skrzynkę przed ponowieniem.

## Publikacja

Push do `main` lub ręczne uruchomienie workflow **Docker Hub** publikuje obraz Linux amd64 jako `LOGIN_DOCKERHUB/zte-mf297d` z tagami `latest` i pełnym SHA commitu. Workflow używa sekretów `LOGIN_DOCKERHUB` oraz `PAT_DOCKERHUB_TOKEN`. Konfigurację modemu i token API podaje operator hosta w pliku `.env`.

Materiały porównawcze: [routerapi.sh](https://github.com/benniven/ZTE-MF297D-API/blob/main/routerapi.sh), [wariant Nordic1](https://github.com/satyamisme/ZTE-MF297D_Nordic1_B0X-WPA3/blob/main/README.md), [dokumentacja API ZTE](https://github.com/wijayamin/zte-modem-api-docs).
