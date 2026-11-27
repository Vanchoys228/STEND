# Uvicorn Load Testing Lab

Учебный HTTP-сервис для исследования производительности, масштабируемости и отказоустойчивости контейнеризированных приложений. Первый этап: один FastAPI-сервис под Uvicorn, Docker и ручная панель тестирования. База данных и внешние сервисы не нужны.

## Архитектура

```text
Браузер / curl / будущий K6 → HTTP :8000 → Uvicorn worker → FastAPI
                                                          ├─ тестовые API
                                                          ├─ HTML / CSS / JS
                                                          └─ /health
```

FastAPI маршрутизирует запросы, валидирует параметры и формирует OpenAPI. Uvicorn запускает ASGI-приложение и обслуживает соединения. Интерфейс использует Fetch API и тот же origin, поэтому внутренние адреса не зашиты в JavaScript. Критически важного состояния запросов нет; история последних 30 запросов существует только в памяти вкладки.

## Запуск через Docker Compose

Нужны Docker Engine и Compose v2 (или работающий Docker Desktop):

```sh
docker compose up --build
```

Откройте [панель](http://localhost:8000/), [Swagger UI](http://localhost:8000/docs) и [health](http://localhost:8000/health).

```sh
docker compose ps
docker compose logs -f uvicorn-lab
docker compose down
```

Образ использует официальный `python:3.12-slim`, отдельного пользователя UID 10001 и Python healthcheck без curl. Uvicorn получает сигналы напрямую благодаря exec-форме CMD; Compose даёт 20 секунд на завершение активных запросов. Порт 8000 опубликован на интерфейсах хоста согласно заданию.

## Локальный запуск без Docker

Python 3.12+; проверено на Python 3.12.7. PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Linux/macOS:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

`--reload` можно добавить для разработки (он несовместим с несколькими workers).

## API и контракты

Все API возвращают JSON, кроме `/api/payload` (текст). Ошибки валидации параметров — HTTP 422 с `detail`. Искусственные ошибки не останавливают процесс и не меняют `/health`.

| Метод | Путь | Поведение |
|---|---|---|
| GET | `/api/fast` | `ok`, `endpoint`, `instance_id`, реальный `pid`, UTC `timestamp` |
| GET | `/api/delay?ms=500` | 0–10000 ms; `requested_ms`, фактическое `elapsed_ms`, instance/PID |
| GET | `/api/cpu?ms=100` | 1–2000 ms; вычислительный цикл, `elapsed_ms`, `iterations`, `checksum`, instance/PID |
| GET | `/api/status/{code}` | Только 200, 400, 429, 500, 503; JSON с `status_code`, `simulated`, `ok`, instance/PID |
| GET | `/api/payload?kb=100` | 1–1024 KiB; ровно `kb * 1024` ASCII-байт `x`, `text/plain` |
| POST | `/api/echo` | `application/json`; возвращает `{data: <входной JSON>, instance_id, pid}` |
| GET | `/health` | `{status: "ok", instance_id}` |
| GET | `/api/info` | Имя, версия, instance, PID, Python и uptime в секундах |

Echo принимает любой JSON: объект, массив, строку, число, boolean или null. Максимум **65536 байт тела**, включая пробелы и синтаксис; лимит проверяется при потоковом чтении, в том числе без Content-Length. Невалидный JSON, NaN/Infinity и слишком глубокая вложенность дают 400; превышение лимита — 413; неверный Content-Type — 415. Тела и query-параметры не записываются в журнал.

В ответах есть `X-Instance-ID`, `X-Worker-PID`, `X-Request-ID`; идентификатор запроса также присутствует в журнале. Payload сохраняет точный размер тела независимо от заголовков.

### Примеры curl

В PowerShell используйте `curl.exe`, чтобы избежать старого alias `curl` → Invoke-WebRequest. Следующие команды даны для bash:

```sh
curl -i http://localhost:8000/api/fast
curl -i 'http://localhost:8000/api/delay?ms=500'
curl -i 'http://localhost:8000/api/cpu?ms=100'
curl -i http://localhost:8000/api/status/503
curl -o payload.txt 'http://localhost:8000/api/payload?kb=100'
curl -i -X POST http://localhost:8000/api/echo \
  -H 'Content-Type: application/json' -d '{"message":"Hello, lab!"}'
```

Пример Echo в PowerShell:

```powershell
Invoke-RestMethod http://localhost:8000/api/echo -Method Post -ContentType 'application/json' -Body '{"message":"Hello, lab!"}'
```

## Как проверить работоспособность

После запуска:

```sh
curl -f http://localhost:8000/health
curl -f http://localhost:8000/api/info
curl -f http://localhost:8000/api/fast
curl -i http://localhost:8000/api/status/500
curl -f http://localhost:8000/health
```

1. Откройте `/`: статус «В сети», настоящий instance, PID и uptime. Обновление сервиса выполняется при открытии страницы и кнопкой, без периодического опроса.
2. Отправьте запрос из каждой карточки. Ожидаемые HTTP-ошибки отображаются как ответы, а не как ошибки сети.
3. В инспекторе проверьте URL, метод, статус, время до полного чтения тела, размер, заголовки и тело. Размер — байты декодированного UTF-8 тела, без HTTP-заголовков; сжатие сейчас не используется.
4. Большие ответы отображаются и копируются только с предпросмотром до 4096 символов. Полный ответ можно получить через curl.
5. Отправьте невалидный JSON; панель не отправит его. Для проверки серверной валидации используйте curl/Swagger.
6. Переключите тему, скопируйте результат, очистите историю. Перезагрузка страницы очищает историю; тема сохраняется, если доступен localStorage.
7. Остановите сервис и отправьте запрос: панель покажет ошибку сети. Тайм-аут ручного запроса — 15 секунд, включая чтение тела.

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS: аналогично через `.venv/bin/python`. Тесты используют pytest и HTTPX, запускают ASGI-приложение в процессе и не требуют занятого порта или Docker. Покрыты API, границы параметров, статусы, точные размеры payload, Echo и лимит потокового тела, HTML/Swagger/static и JSON-журнал. CPU-тест занимает только несколько миллисекунд.

Прямые версии зависимостей находятся в `requirements.in` и `requirements-dev.in`; все транзитивные зависимости зафиксированы в соответствующих `.txt`. Для осознанного обновления используйте `uv pip compile requirements.in -o requirements.txt` и `uv pip compile requirements-dev.in -o requirements-dev.txt`, затем повторите тесты. Тег базового Docker-образа обновляемый; для строгой воспроизводимости образа в CI закрепите проверенный digest.

## Конфигурация и workers

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `INSTANCE_ID` | `uvicorn-1` | Имя экземпляра в ответах и логах |
| `UVICORN_WORKERS` | `1` | Положительное число процессов Uvicorn |

Uvicorn сам читает `UVICORN_WORKERS`, дополнительный shell-entrypoint не нужен. PowerShell:

```powershell
$env:UVICORN_WORKERS = '2'
docker compose up --build -d --force-recreate
```

Либо создайте `.env` рядом с compose.yaml:

```dotenv
INSTANCE_ID=uvicorn-1
UVICORN_WORKERS=2
```

Для локального запуска можно явно передать `--workers 2`. Каждый процесс имеет собственные PID и uptime. Dashboard показывает PID запроса, который обслужил `/api/info`, а после ручного запроса — PID из его заголовка. Uptime остаётся снимком последнего `/api/info`; он не является агрегатом контейнера.

## I/O-bound и CPU-bound

`/api/delay` уступает event loop через `asyncio.sleep`: пока запрос ждёт, один worker может обслуживать другие соединения. Короткие ожидания могут округляться планировщиком ОС; приложение измеряет реальный интервал через монотонный `perf_counter`.

`/api/cpu` — намеренно `async def` без `await` внутри вычислительного цикла. Он занят вычислениями до целевого wall-clock интервала и блокирует event loop данного worker. Это **учебный эксперимент**: в обычном production-приложении тяжёлые вычисления выносят в отдельные процессы/задачи. Асинхронность сама по себе не делает вычисления параллельными. Под конкуренцией за CPU длительность запроса не равна гарантированному количеству CPU-времени.

Для демонстрации выполните CPU-запрос в одном терминале, а `/api/fast` — в другом. При одном worker быстрый запрос может ждать завершения CPU-цикла. Повторите с двумя workers: другой процесс способен обработать быстрый запрос, но распределение зависит от соединений и планировщика. Панель не создаёт массовую нагрузку; для воспроизводимых численных выводов потребуется внешний генератор.

## Логи

Маршрут нормализован, например `/api/status/{code}`; неизвестные маршруты объединены в `unmatched`, файлы — в `/static`. Время в журнале измеряется до отправки последнего ASGI-сообщения: это серверное время обработки, а не клиентская задержка сети.

JSON access-логи пишутся в stdout: `event`, `request_id`, `method`, `route`, `status`, `duration_ms`, `instance_id`, `pid`. Uvicorn access-log отключён, чтобы не дублировать запросы и не записывать сырые URL. Служебные стартовые сообщения Uvicorn остаются в стандартном формате. Тела запросов и ответов не логируются.

## Структура

```text
app/
  config.py                # окружение, версия, лимит Echo
  main.py                  # приложение, health/info, журнал
  routes/testing.py        # шесть экспериментальных endpoints
  templates/index.html     # панель управления
  static/css/style.css     # адаптивная тёмная/светлая тема
  static/js/app.js          # Fetch, инспектор, история, валидация
tests/test_api.py           # API и граничные сценарии
Dockerfile / compose.yaml  # один сервис uvicorn-lab
requirements*.in / *.txt   # исходные и зафиксированные зависимости
pytest.ini                 # настройки тестов
```

## Ограничения и дальнейшее развитие

Это локальный учебный стенд без аутентификации, постоянного хранения и ограничителя частоты. CPU endpoint позволяет блокировать worker, статусный endpoint только имитирует ошибки. Healthcheck также может задерживаться при перегруженном event loop. CPU/RAM/RPS в панели не показываются, потому что панель их не измеряет. Swagger UI загружает свои стандартные ресурсы с CDN и требует доступа к ним; основная панель работает без внешних ресурсов.

Следующие этапы, без изменения контрактов API:

1. Запустить несколько копий одного образа с разными `INSTANCE_ID`, расположить NGINX перед ними и убрать конфликтующие host-порты. `docker compose --scale` сейчас конфликтует с фиксированным портом 8000; это не готовая схема балансировки.
2. Добавить внешний K6 с отдельными сценариями fast/delay/cpu/status/payload/echo; сравнивать instance/PID и ошибки.
3. Сохранять результаты внешних нагрузочных прогонов в файлы и сравнивать throughput, latency и долю ошибок между конфигурациями workers.
4. Для тестов падения останавливать контейнеры и измерять восстановление сервиса. `/api/status/500` имитирует только HTTP-ошибку.

Официальные источники: [FastAPI: async и конкуренция](https://fastapi.tiangolo.com/async/), [настройки Uvicorn](https://uvicorn.dev/settings/).

## Результаты проверки в рабочем окружении

14 ноября 2026 года, Windows, Python 3.12.7:

- 36 pytest-проверок проходят, без предупреждений. Дополнительно проверено, что delay не блокирует быстрый запрос.
- В настоящем Chromium проверены все шесть карточек, HTTP 503, размер и сокращение payload, валидация JSON, копирование, обе темы, очистка истории и ошибка при отключении сети.
- Вёрстка проверена на ширине 1512 и 390 px; горизонтального переполнения страницы нет. Снимки находятся в `output/playwright/` (служебные файлы исключены из Git и Docker).
- `docker compose config --quiet` проходит. `docker compose up --build -d` не смог выполнить сборку: локальный движок ответил `Docker Desktop is unable to start`. Сборка, healthcheck и остановка контейнера в этом окружении **не проверены**.
- Локальный Uvicorn запускается, HTTP-запросы обслуживаются. При наличии системного HTTP-прокси исключите `localhost` и `127.0.0.1` через `NO_PROXY`, чтобы локальные проверки не уходили во внешний прокси.
