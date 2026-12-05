# ZTE MF297D — SMS przez REST i MCP

Serwis udostępnia REST i MCP pod wspólnym portem **37841**, a panel SMS na oddzielnym porcie **38473**. Panel umożliwia wysyłkę, odczyt i usuwanie SMS-ów oraz konfigurację przekazywania nowych wiadomości na e-mail.

## Dostęp i aktualizacje

| Adres | Przeznaczenie | Uwierzytelnienie |
|---|---|---|
| `https://sms.xlap.pl/` | Panel i książka adresowa | Sesja Cloudflare Access |
| `https://sms.xlap.pl/mcp` | MCP dla klientów OAuth | Managed OAuth Cloudflare Access. Aplikacja sprawdza podpis JWT, wystawcę, termin ważności i audience aplikacji MCP. |
| `https://mcp.sms.xlap.pl/mcp` | MCP dla klientów z prostym tokenem | `Authorization: Bearer <API_TOKEN>` |
| `https://sms.xlap.pl/sms.do` | Wysyłka zgodna z opisanym zakresem SMSAPI | `Authorization: Bearer <API_TOKEN>` |

Wszystkie cztery trasy przechodzą przez tunel. Dla ostatnich dwóch ścieżek skonfiguruj wyjątek Access. Dla ścieżki OAuth ustaw na serwerze `CF_ACCESS_ISSUER` (adres organizacji HTTPS) oraz `CF_ACCESS_MCP_AUD` (audience aplikacji). W LAN działa Bearer.

### Książka adresowa i wybór odbiorcy

W panelu **Książka adresowa → Dodaj** zapisz imię i nazwisko, pseudonim, telefon i e-mail. SQLite przydziela trwałe ID. Pola `number` w JSON wysyłki SMS i `to` w JSON e-maila przyjmują ID, nazwę, pseudonim, telefon albo e-mail. Przykład MCP: `{"name":"send_email","arguments":{"mail":{"to":"Tomek","subject":"Stan","text":"Gotowe"}}}`. Resolver najpierw sprawdza pełne dopasowanie bez rozróżniania wielkości liter. Pełny adres kanału można podać bez zakładania kontaktu. Jedno częściowe dopasowanie wybiera kontakt. Przy kilku zgodnych rekordach należy podać ID. Brak danych danego kanału powoduje błąd przed wysyłką.

### Pojemność skrzynki

Proces co 30 sekund odczytuje pojemność i sumę wiadomości odebranych, wysłanych oraz szkiców oddzielnie dla modemu i SIM. Od progu **pojemność minus 10** usuwa jeden najstarszy wpis w danej pamięci w cyklu. Porównuje czas z firmware i ID przy jednakowym czasie. Niepełna lista albo nieczytelna data wstrzymuje usuwanie.

### Publikacja i aktualizacja Synology

Push do `main` uruchamia Ruff, budowę i E2E przez HTTP na obu portach kontenera. Dopiero po sukcesie workflow publikuje przetestowany obraz na Docker Hub z tagami SHA i `latest`. Test korzysta z trybu `test=1` ścieżki SMSAPI. Na NAS projekt Compose używa `concept5400/zte-mf297d:latest` oraz etykiet `wud.watch=true`, `wud.watch.digest=true` i `wud.trigger.include=docker.basicmemory`, zgodnych z nazwą działającego wyzwalacza WUD.

## Uruchomienie na Synology przez Portainer

Kontener **MODEM-LTE** musi mieć trasę do routera oraz połączenie z API Resend. Poniżej przykład definicji stosu. W Portainerze ustaw zmienne środowiskowe lub wczytaj je z pliku przygotowanego według `.env.example`. `TUNNEL_NETWORK` oznacza istniejącą sieć Docker współdzieloną z procesem cloudflared. `LOGIN_DOCKERHUB` to nazwa konta publikującego obraz.

```yaml
services:
  modem:
    image: ${LOGIN_DOCKERHUB}/zte-mf297d:latest
    container_name: MODEM-LTE
    labels:
      wud.watch: "true"
      wud.watch.digest: "true"
      wud.trigger.include: docker.basicmemory
    restart: unless-stopped
    ports:
      - "37841:37841"
    volumes:
      - modem-data:/data
    networks:
      - tunnel
    environment:
      CF_ACCESS_ISSUER: ${CF_ACCESS_ISSUER:-}
      CF_ACCESS_MCP_AUD: ${CF_ACCESS_MCP_AUD:-}
      ZTE_IP: ${ZTE_IP:-192.168.0.1}
      PASSWORD: ${PASSWORD:?}
      SMS_DEFAULT_TO: ${SMS_DEFAULT_TO:-}
      EMAIL_DEFAULT_TO: ${EMAIL_DEFAULT_TO:-}
      TEL_NUMBER: ${TEL_NUMBER:-}
      TEL_NATALIA: ${TEL_NATALIA:-}
      TEL_TOMEK: ${TEL_TOMEK:-}
      TEL_TOMEK_FIRMOWY: ${TEL_TOMEK_FIRMOWY:-}
      API_TOKEN: ${API_TOKEN:?}
      RESEND_API_KEY: ${RESEND_API_KEY:-}
      RESEND_FROM: ${RESEND_FROM:-modem@xlap.pl}
networks:
  tunnel:
    external: true
    name: ${TUNNEL_NETWORK:?}
volumes:
  modem-data:
```

| Dostęp | Adres docelowy | Uwierzytelnienie |
|---|---|---|
| REST i MCP z LAN | `http://IP_SYNOLOGY:37841` | Bearer API_TOKEN |
| REST i MCP przez tunel | `http://MODEM-LTE:37841` | Cloudflare Access na publicznym hoście i Bearer API_TOKEN w aplikacji |
| Panel przez tunel | `http://MODEM-LTE:38473` | Cloudflare Access na drugim publicznym hoście |

Port GUI pozostaje wewnętrzny w sieci Docker. Panel i jego trasy SMS nie mają logowania aplikacyjnego. Każdy klient z bezpośrednim dostępem do portu kontenera 38473 może z nich korzystać. Konfigurację hostów tunelu i polityk Access wykonuje operator. Oba serwery współdzielą jedną kolejkę dostępu do modemu w ramach jednego procesu.

## Konfiguracja

| Zmienna | Znaczenie |
|---|---|
| `ZTE_IP` | IPv4 modemu, domyślnie `192.168.0.1`. Alias `ZTE_I`. |
| `PASSWORD` | Wymagane hasło panelu ZTE. |
| `SMS_DEFAULT_TO` | Domyślny odbiorca wiadomości SMS w GUI, REST i MCP. W razie pominięcia pobierany z `TEL_TOMEK`. |
| `EMAIL_DEFAULT_TO` | Domyślny odbiorca wysyłki e-mail w REST i MCP. |
| `TEL_NUMBER` | Historyczna zmienna konfiguracji numeru SIM. |
| `TEL_NATALIA`, `TEL_TOMEK`, `TEL_TOMEK_FIRMOWY` | Numery do pierwszego zasilenia książki adresowej. Późniejsze zmiany zapisuj w panelu. |
| `API_TOKEN` | Wymagany token ASCII do REST i MCP. |
| `RESEND_API_KEY` | Klucz Resend z prawem wysyłki, potrzebny dla e-maili i forwardowania. |
| `RESEND_FROM` | Nadawca Resend, domyślnie `modem@xlap.pl`. |
| `DATA_DIR` | W obrazie `/data`, przy uruchomieniu z kodu katalog `data`. Proces kontenera (UID 65534) potrzebuje prawa zapisu. |

Adres odbiorcy forwardowania ustawia się w panelu. GitHub Actions publikuje obraz. Sekrety repozytorium i zmienne środowiskowe Portainera są konfigurowane osobno. Przy uruchomieniu przez Docker CLI konfigurację aplikacji można przekazać przez `--env-file .env`.

## Klient SMSAPI — wysyłka przez kartę SIM

Dla natychmiastowej wysyłki z oficjalnego klienta Python ustaw bazę na adres API z końcowym ukośnikiem i użyj tokenu skonfigurowanego w `API_TOKEN`. Klient sam dopisuje `sms.do`. W LAN wystarczy Bearer. Przy dostępie przez publiczny host obowiązuje także skonfigurowana polityka Cloudflare Access. Klient obsługujący wyłącznie Bearer potrzebuje dostępu przez LAN albo połączenia, które już spełnia tę politykę.

```python
import os
from smsapi.client import Client

client = Client("http://IP_SYNOLOGY:37841/", access_token=os.environ["API_TOKEN"])
for result in client.sms.send(to="48500100200", message="Próba", test=1):
    print(result.id, result.number, result.parts)
for contact in client.contacts.list_contacts():
    print(contact.first_name, contact.last_name, contact.phone_number)
```

| Trasa | Żądanie i wynik |
|---|---|
| `POST /sms.do` | Parametry w query string, formularzu URL-encoded lub multipart. Wymaga Bearera. Domyślna odpowiedź tekstowa to `OK:<id>:0` lub `ERROR:<kod>`. Dla wielu odbiorców odpowiedzi tekstowe zawierają też numer i są oddzielone średnikami. |
| `GET /sms.do` | Ten sam kontrakt wysyłki z parametrami w URL. Do wysyłki zalecany jest POST. |
| `GET /contacts` na porcie API | Odczyt skonfigurowanych kontaktów w formacie `{"size":1,"collection":[{"id":"1","first_name":"Natalia","last_name":"Czaplińska","phone_number":"48500100200"}]}`. Dostępne są `offset`, `limit`, `sort`, wyszukiwanie `q` i filtrowanie po numerze, imieniu lub nazwisku. |

| Parametry wysyłki | Zachowanie adaptera |
|---|---|
| `to`, `message`, `from` | Jeden numer albo lista rozdzielona przecinkami. Dziewięć cyfr oznacza numer polski. Numery międzynarodowe można podać z prefiksem kraju, `+` albo `00`. Nadawcą jest karta SIM. Dopuszczalne `from` to puste lub `2way`. |
| `format=json`, `details=1` | Wynik zawiera `count` i `list`. Każdy wpis ma `id`, `points`, `number`, `date_sent`, `submitted_number`, `status`, `error`, `idx` i `parts`. Dla zwykłej wysyłki `details` dodaje tekst, długość, części i listę odrzuconych numerów. Punkty wynoszą zero. ID nadaje lokalny adapter. |
| `test=1` | Walidacja i odpowiedź bez wysłania SMS-a. Przy rzeczywistej wysyłce status `SENT` oznacza potwierdzenie modemu. |
| `encoding`, `normalize`, `nounicode`, `max_parts` | UTF-8, Windows-1250 i ISO-8859-2. Bez jawnego kodowania adapter próbuje UTF-8, a następnie Windows-1250. Limity uwzględniają rozszerzony alfabet GSM i jednostki UTF-16. Maksymalnie 10 części. |
| `idx`, `check_idx=1` | Identyfikator użytkownika. Przy wielu numerach identyfikatory rozdziela znak pipe. Rezerwacja w SQLite w `DATA_DIR` chroni przed ponowieniem przez 24 godziny, również po utracie odpowiedzi modemu. |
| `skip_foreign`, `allow_duplicates`, `param1`–`param4` | Pomijanie numerów zagranicznych, dopuszczanie duplikatów i podstawienia `[%1%]`–`[%4%]`. Wartości dla kolejnych odbiorców rozdziela znak pipe. |
| `date`, `date_validate` | Data przeszła oznacza natychmiastową wysyłkę. Przyszły termin zwraca błąd usługi. |

Błędy aplikacyjne mają postać np. `{"error":13,"message":"No correct phone numbers","invalid_numbers":[... ]}` przy `format=json`. Przykładowe kody to 11 (treść), 12 (liczba części), 13 (odbiorca), 14 (pole nadawcy), 53 (powtórzony idx), 110 (niedostępna opcja) i 200 (błąd wysyłki modemu). Operacja jest synchroniczna i wysyła kolejne wiadomości pojedynczo. Przy większych listach uwzględnij czas wykonania w kliencie.

**Zakres zgodności:** adapter obsługuje opisaną wyżej wysyłkę i odczyt kontaktów. Harmonogram, nazwy nadawcy Pro, kanały Fast/Flash, callbacki doręczeń, hostowane szablony, grupy i usługi marketingowe wymagają dodatkowej implementacji lub usług operatora. Żądanie z niedostępną opcją wysyłki jest odrzucane przed nadaniem. Interfejs GUI i katalog MCP mają odrębne kontrakty. [Dokumentacja SMSAPI](https://www.smsapi.pl/docs)

## Jak wywołać API

W przykładach używamy powłoki z `curl`. Ustaw `API_TOKEN` na wartość z konfiguracji serwera, a następnie:

```sh
BASE=http://127.0.0.1:37841
AUTH="Authorization: Bearer ${API_TOKEN}"
```

Każde żądanie, również pobranie schematu i otwarcie strumienia SSE, wymaga nagłówka `Authorization: Bearer <API_TOKEN>`. REST zwraca JSON. Dane identyfikacyjne, daty i liczniki pochodzące z firmware mogą mieć postać ciągów znaków. Poniższe wartości w przykładach są ilustracyjne.

| Operacja | REST | MCP |
|---|---|---|
| Wyślij e-mail | `POST /emails` | `send_email` |
| Konfiguracja forwardowania | `GET /forwarding`, `PUT /forwarding` | Panel i REST |
| Wyślij SMS | `POST /sms` | `send_sms` |
| Odczytaj stronę wiadomości | `GET /sms` | — |
| Usuń pojedynczą wiadomość | `DELETE /sms/{message_id}` | — |
| Sprawdź pamięć wiadomości | `GET /sms/capacity` | — |
| Odczytaj stan modemu | `GET /status` | — |

### POST /sms · send_sms

Wysyła wiadomość z karty SIM modemu. REST przyjmuje obiekt JSON w treści żądania. W MCP ten sam obiekt jest wartością wymaganego argumentu `sms`.

| Pole | Typ | Wymagane | Reguła |
|---|---|---|---|
| `message` | string | tak | 1–160 znaków. Długość rozliczanego segmentu SMS zależy od kodowania. |
| `number` | string lub null | nie | Dziewięć cyfr krajowych lub międzynarodowy numer E.164. Spacje, kropki, myślniki i nawiasy są pomijane. Domyślny odbiorca po pominięciu lub podaniu null pochodzi z konfiguracji `SMS_DEFAULT_TO`. |

```sh
curl -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"message":"Test z ZTE"}' "$BASE/sms"
```

**MCP** `{"name":"send_sms","arguments":{"sms":{"message":"Test z ZTE","number":"+48123456789"}}}`

**Wynik REST 200** `{"status":"success"}`. Modem zakończył wysyłkę. Potwierdzenie odbioru przez telefon jest odrębnym zdarzeniem. Ponowienie wywołania może wysłać drugą wiadomość.

### GET /sms

Parametry REST są w query string. Wszystkie są opcjonalne.

| Pole | Typ | Domyślnie | Znaczenie |
|---|---|---:|---|
| `page` | integer ≥ 0 | 0 | Indeks strony, od zera. |
| `limit` | integer 1–500 | 50 | Maksymalna liczba wpisów zwracanych na stronę. Wrapper dzieli lokalnie listę pobraną z modemu (do 500 wpisów). |
| `store` | integer 0 lub 1 | 1 | 1 wybiera pamięć modemu, 0 pamięć SIM. |

```sh
curl -H "$AUTH" "$BASE/sms?page=0&limit=10&store=1"
```

**Wynik REST 200** zawiera tablicę `messages`. Pusta strona ma postać `{"messages":[]}`.

```json
{"messages":[{"id":"18","number":"+48123456789","content":"0054006500730074","text":"Test","tag":"2","date":"26,12,03,12,00,00,+1","draft_group_id":""}]}
```

Do usuwania użyj `id`. Pole `number` identyfikuje drugą stronę korespondencji. Wrapper dekoduje szesnastkowe `content` jako UTF-16BE do pola `text`. Błąd dekodowania daje `text: null`; oryginalna treść pozostaje w `content`. Pola `date` (czas), `tag` (oznaczenie wpisu) i `draft_group_id` (grupa szkicu) mają format firmware.

### DELETE /sms/{message_id}

Wymagany parametr ścieżki `message_id` jest liczbą całkowitą ≥ 0. Wybierz ID z aktualnej listy. Operacja usuwa wskazany wpis z modemu.

```sh
# Ustaw MESSAGE_ID na identyfikator wpisu przeznaczonego do usunięcia.
curl -X DELETE -H "$AUTH" "$BASE/sms/${MESSAGE_ID}"
```

**Wynik REST 200** `{"status":"success"}`. Aby potwierdzić stan skrzynki, pobierz ponownie listę wiadomości.

### GET /sms/capacity

Bez parametrów. Zwraca pojemność i wykorzystanie obu pamięci. Prefiks `sms_nv_` oznacza pamięć modemu, a `sms_sim_` pamięć SIM. W każdej grupie `total` to pojemność, `rev_total` to liczba odebranych, `send_total` wysłanych, a `draftbox_total` szkiców. Przed obliczaniem sum zamień wartości na liczby.

```sh
curl -H "$AUTH" "$BASE/sms/capacity"
```

**Przykład wyniku REST 200**

```json
{"sms_nv_total":"100","sms_nv_rev_total":"14","sms_nv_send_total":"2","sms_nv_draftbox_total":"1","sms_sim_total":"25","sms_sim_rev_total":"0","sms_sim_send_total":"0","sms_sim_draftbox_total":"0"}
```

### GET /status

Bez parametrów. Zwraca identyfikatory oprogramowania (`wa_inner_version`, `cr_version`), technologię radiową (`network_type`), stan sesji danych (`ppp_status`) i moc sygnału referencyjnego LTE w dBm (`lte_rsrp`).

```sh
curl -H "$AUTH" "$BASE/status"
```

**Przykład wyniku REST 200**

```json
{"wa_inner_version":"BD_TMOPLMF297DMODV1.0.0B05 [Feb 24 2023 17:53:52]","cr_version":"CR_STDPLMF297DV1.0.0B10","network_type":"LTE_A","ppp_status":"ipv4_ipv6_connected","lte_rsrp":"-116"}
```

### POST /emails · send_email

Wysyła e-mail tekstowy przez Resend. Wymaga Bearer i skonfigurowanego nadawcy. Wymagane są temat i treść. Pominięcie `to` wybiera `EMAIL_DEFAULT_TO`. `to` jest jednym adresem pocztowym (do 254 znaków), `subject` ma 1–250 znaków, a `text` 1–100000 znaków.

```sh
curl -H "$AUTH" -H 'Content-Type: application/json' --data '{"to":"kontakt@example.org","subject":"Stan łącza","text":"Połączenie działa."}' "$BASE/emails"
```

**MCP** `{"name":"send_email","arguments":{"mail":{"to":"kontakt@example.org","subject":"Stan łącza","text":"Połączenie działa."}}}`

**Wynik REST 200** zawiera `{"id":"49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}`. To identyfikator przyjęcia przez Resend. Błędy konfiguracji i komunikacji z Resend dają 502, błędy danych 422. [API Resend](https://resend.com/docs/api-reference/emails/send-email)

### GET /forwarding i PUT /forwarding

GET zwraca bieżące ustawienia i stan kolejki. PUT zapisuje przełącznik `enabled` (wymagany boolean) i opcjonalny `recipient` (adres e-mail). Pominięcie odbiorcy lub przekazanie null zachowuje ostatni adres. Pierwsze włączenie wymaga adresu. Odpowiedź 200 ma ten sam kształt w obu operacjach. Konfiguracja jest dostępna również w GUI.

```sh
curl -H "$AUTH" "$BASE/forwarding"
curl -X PUT -H "$AUTH" -H 'Content-Type: application/json' --data '{"enabled":true,"recipient":"kontakt@example.org"}' "$BASE/forwarding"
curl -X PUT -H "$AUTH" -H 'Content-Type: application/json' --data '{"enabled":false}' "$BASE/forwarding"
```

```json
{"enabled":true,"recipient":"kontakt@example.org","pending":0,"last_error":null}
```

Początkowo przekazywanie jest wyłączone. Włączenie zapisuje obecny stan obu pamięci. Proces co 30 sekund po zakończeniu poprzedniego cyklu sprawdza odebrane SMS-y (tag 0 lub 1) i przekazuje nowe wpisy na wybrany adres. SMS usunięty przed odczytem może zostać pominięty. Stan przełącznika, odbiorca, identyfikatory i wiadomości oczekujące na wysyłkę są przechowywane w SQLite. Po restarcie z tym samym wolumenem przesyłanie jest wznawiane. Pole `pending` oznacza liczbę oczekujących e-maili, `last_error` ostatni błąd bieżącego procesu.

Zmiana odbiorcy dotyczy nowo wykrytych SMS-ów. Wyłączenie zatrzymuje forwarding i usuwa niewysłane pozycje z kolejki. Ponowna aktywacja zaczyna od aktualnej zawartości skrzynek. Przy ponowieniu po błędzie worker wysyła ten sam klucz idempotencji. Resend pamięta taki klucz przez 24 godziny. [Klucze idempotencji Resend](https://resend.com/docs/dashboard/emails/idempotency-keys)

### Trasy panelu WWW (port 38473)

Panel grupuje wiadomości według numeru. W widoku rozmowy podaje kierunek, nazwę znanego kontaktu, numer oraz czas wiadomości. Wybierz **Nowa**, aby wskazać kontakt z listy albo wpisać numer ręcznie. Książka adresowa umożliwia wyszukiwanie, dodawanie, edycję i usuwanie kontaktów oraz rozpoczęcie rozmowy. Usunięcie SMS aktualizuje bieżący wątek w miejscu. Kontakty bez przypisanego numeru są oznaczone na liście. Odczyt, wysyłka, usuwanie i zapis ustawień działają asynchronicznie. Aktywna karta odświeża rozmowy co 15 sekund.

| Trasa GUI | Działanie |
|---|---|
| `GET /` | Widok rozmów. |
| `GET /contacts/resolve?value=...` | Rozpoznaje odbiorcę SMS przed otwarciem rozmowy. |
| `GET /preferences` | Pole `default_number` wskazuje odbiorcę nowej rozmowy. |
| `GET /contacts` | Lista kontaktów SQLite z polami `id`, `name`, `number`, `email` i `nickname`. Pusty numer oznacza brak konfiguracji. |
| `POST /contacts` | Dodaj kontakt. JSON z nazwą `name` i polami `number`, `email`, `nickname`. Zwraca kontakt i HTTP 201. |
| `PUT /contacts/{id}` | Zmień nazwę i numer. Zwraca kontakt lub 409 dla zajętego numeru. |
| `DELETE /contacts/{id}` | Usuń kontakt, zwraca jego ID. Brak kontaktu zwraca 404. |
| `GET /sms`, `DELETE /sms/{message_id}` | Lista i usuwanie jak w REST. |
| `POST /sms` | Pola `message`, `number` i opcjonalne `confirmed` (domyślnie false). Po usunięciu odstępów, nawiasów, kropek i myślników panel dopisuje `+48` do dziewięciu cyfr. Akceptuje również `+48` i dziewięć cyfr. Dla innego niepustego adresu serwer zwraca 409 z `{"detail":{"confirm_number":"8080"}}`. Dopiero po potwierdzeniu panel ponawia żądanie z `confirmed:true` i wysyła na pokazany adres, np. krótki numer bez prefiksu. Wynik wysyłki zależy od modemu i operatora. |
| `GET /forwarding`, `PUT /forwarding` | Stan i zapis ustawień przekazywania jak w REST. |

Żądania panelu korzystają z sesji Cloudflare Access. Reguła potwierdzania nietypowego numeru dotyczy portu GUI. REST i MCP na porcie 37841 przyjmują również dziewięć cyfr bez prefiksu.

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
```

`tools/list` zwraca nazwy i schematy wejścia w `result.tools[].inputSchema`. Przy `tools/call` odczytaj `result.isError` i bloki `result.content`. Wynik operacji jest dostępny jako tekst JSON w bloku typu `text`. Przy błędzie narzędzia `isError` może być prawdziwe mimo HTTP 200. Błąd samego protokołu ma pole `error` w kopercie JSON-RPC.

## Komunikacja z routerem

Wrapper używa `/goform/goform_get_cmd_process` do odczytu i `/goform/goform_set_cmd_process` do poleceń. Każda operacja otwiera sesję przez `LD` i `LOGIN`, korzysta z ciasteczka panelu i kończy sesję przez `LOGOUT`. Polecenia korzystają z parametru `AD` wyliczonego z wersji firmware i `RD`. Skrzynkę obsługują `sms_data_total`, `SEND_SMS`, `DELETE_SMS` i `sms_capacity_info`. Po zapisie wrapper sprawdza `sms_cmd_status_info` (operacja 4 dla wysyłki, 6 dla usunięcia). Kod 3 oznacza wykonanie przez modem. Potwierdzenie doręczenia wymaga osobnego źródła. Przy błędzie komunikacji REST zwraca 502. Po przerwaniu żądania zapisu sprawdź skrzynkę przed ponowieniem.

## Publikacja

Push do `main` lub ręczne uruchomienie workflow **Docker Hub** publikuje obraz Linux amd64 jako `LOGIN_DOCKERHUB/zte-mf297d` z tagami `latest` i pełnym SHA commitu. Workflow używa sekretów `LOGIN_DOCKERHUB` oraz `PAT_DOCKERHUB_TOKEN`. Konfigurację modemu i token API podaje operator hosta w pliku `.env`.

Materiały porównawcze: [routerapi.sh](https://github.com/benniven/ZTE-MF297D-API/blob/main/routerapi.sh), [wariant Nordic1](https://github.com/satyamisme/ZTE-MF297D_Nordic1_B0X-WPA3/blob/main/README.md), [dokumentacja API ZTE](https://github.com/wijayamin/zte-modem-api-docs).
