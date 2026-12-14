# LeadFinder Poland — запуск та перевірка

## Що ти здаєш

Автоматизація пошуку B2B-клієнтів для агенції AI-автоматизації: n8n + Python/FastAPI + SQLite. Початковий сегмент — агенції нерухомості у Познані. Це готовий локальний MVP, а не production-сервіс і не система розсилок.

## 1. Запуск через Docker (рекомендую)

1. Встанови Docker Desktop або Docker Engine + Compose. Відкрий термінал у розпакованій папці `leadfinder`.
2. Виконай:

```bash
docker compose up -d --build
docker compose ps
```

3. Відкрий http://localhost:8000/health — має повернути `{"status":"ok"}`.
4. Відкрий http://localhost:5678, створи локальний обліковий запис n8n, якщо він запитає.
5. Створи workflow → меню (три крапки) → Import from File → `workflows/leadfinder.n8n.json`.
6. У ноді Search Configuration залиш `mode: 'demo'`, `city: 'poznan'`, `max_leads: 6`, `refresh_days: 7`, `ai: false`.
7. Натисни Execute workflow, вибери Manual Trigger за потреби. Відкрий вихід останньої ноди Check Run and Summarize.
8. Відкрий http://localhost:8000/ — dashboard. Натисни `see evidence` біля компанії, покажи джерела, оцінку і гіпотези автоматизації.
9. Запусти повторно, онови dashboard. Дублікатів бути не повинно.

### Очікування для чистої бази

| Метрика | 1-й запуск | 2-й запуск |
|---|---:|---:|
| Знайдені записи джерела | 5 | 5 |
| Дублікати в джерелі | 1 | 1 |
| Нові компанії | 4 | 0 |
| Пропущено свіжих | 0 | 4 |
| Високий пріоритет у цьому запуску | 1 | 0 |
| Review у цьому запуску | 1 | 0 |
| Insufficient data у цьому запуску | 2 | 0 |
| Обмеження сайту | 1 | 0 |
| Статус | partial | ok |

`partial` у першому запуску — очікувана поведінка: один сайт забороняє автоматичний доступ через robots.txt. Система не намагається обійти заборону. Друга ітерація показує 0 нових, але dashboard і далі містить 4 компанії. Дані вигадані і позначені DEMO.

## 2. Живий пошук (Live Mode)

Поточна Docker-конфігурація використовує локальні
дані OpenStreetMap від Geofabrik.

### Підготовка геоданих для Познані

```powershell
New-Item -ItemType Directory -Force -Path .\osm-data
curl.exe -L "https://download.geofabrik.de/europe/poland/wielkopolskie-latest.osm.pbf" -o ".\osm-data\wielkopolskie-latest.osm.pbf"
docker compose up -d --build
```

У n8n відкрий Search Configuration та встанови:

- mode: live
- city: poznan
- max_leads: 6
- refresh_days: 7
- ai: false

Запусти workflow через Manual Trigger.

Dashboard: http://localhost:8000/?mode=live

### Підтверджені результати першого Live-запуску

- Знайдено 24 унікальні кандидати.
- Оброблено та збережено 6 компаній.
- Високий пріоритет: 3.
- Потребують додаткового розгляду: 2.
- Недостатньо даних: 1.
- Тривалість виконання: 94.27 секунди.
- Статус: partial через один недоступний сайт.

Система зберігає результати навіть за наявності
окремих помилок під час аналізу сайтів.

Передбачено дедуплікацію, контроль актуальності
записів та експорт CSV.

Локальні геодані необхідно періодично оновлювати.
Live Mode перевірено для Познані.

Автоматичний запуск налаштовано на 09:00 Europe/Warsaw.
Для роботи за розкладом необхідно опублікувати workflow
та залишити Docker запущеним.

## 3. Опціонально: справжній OpenAI API

Ключ не потрібен для базової системи. Для AI-гіпотез скопіюй `.env.example` у `.env`, запиши власний `OPENAI_API_KEY`, виконай `docker compose up -d --build`, зміни `ai: true` у workflow. Модель налаштовується через `OPENAI_MODEL`. Для одного примусового повторного аналізу встанови `refresh_days: 0`, потім поверни 7. AI тільки в live і лише за наявності релевантних сигналів. Статус `ok` у полі `ai_status` означає успішний результат API; `missing_key` / `fallback_rules` означає, що застосовано звичайні правила. ChatGPT Plus не включає оплату OpenAI API. Не показуй ключ на відео, не завантажуй `.env` у GitHub.

## 4. Без Docker, якщо виникнуть проблеми

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux (замість попереднього рядка):
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m leadfinder --mode demo
python -m uvicorn leadfinder.app:app --host 127.0.0.1 --port 8000
```

Відкрий http://localhost:8000/ і http://localhost:8000/docs . У Swagger вибери POST /run → Try it out → Execute. Це резервний запуск Python/API, а не демонстрація активного n8n workflow. Для n8n, встановленого без Docker, зміни адресу HTTP Request на `http://127.0.0.1:8000/run`, якщо обидва процеси на хості.

## 5. Автоматичні тести

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Під час створення пакета пройдено 16 автоматичних тестів.

Додатково підтверджено роботу Docker, n8n, FastAPI,
локального пошуку OpenStreetMap та аналізу реальних
вебсайтів у Live Mode на Windows Docker Desktop.

OpenAI API та автономне виконання за розкладом
потребують окремої перевірки.

Проєкт є функціональним MVP, а не production-сервісом.
## 6. Чекліст здачі

- [ ] Docker та n8n стартують; workflow імпортовано; API health відповідає.
- [ ] Demo перший та повторний запуск відтворюються.
- [ ] Live source підтверджено; збережено власні фактичні результати або чесно задокументовано блокер.
- [ ] Не менше трьох отриманих сигналів звірено із джерелами (якщо доступ дозволено).
- [ ] CSV відкривається, джерела та OSM attribution присутні.
- [ ] Стан partial/failed зрозумілий, дублікати не створюються.
- [ ] AI або реально перевірено, або чітко позначено як опціональну реалізацію, перевірену моками.
- [ ] Workflow опубліковано для live тільки після перевірки.
- [ ] `.env`, ключі, особисті дані та локальну базу не додано до GitHub.
- [ ] Ти можеш пояснити кожну ноду та основні функції Python без підказки.
- [ ] Запис Loom: проблема → рішення → запуск → результат → обмеження → висновок.

## 7. Якщо щось не працює

- `docker compose logs --tail=100 lead-api` — помилки API.
- `docker compose logs --tail=100 n8n` — помилки n8n.
- Порт зайнятий: зміни лише ліву (host) частину порту в compose і відкривай відповідний localhost-порт. Адреса `lead-api:8000` усередині Docker не змінюється.
- HTTP 409: попередній запуск ще йде; не запускай паралельно.
- HTTP 422: перевір city, mode, max_leads, refresh_days, ai.
- Немає нових записів: перевір fresh_skipped, deferred, mode; це може бути штатна поведінка.
- Не видаляй базу для кожної демонстрації. `refresh_days: 0` переаналізує записи, а не створить нові. `docker compose down` не видаляє дані. `down -v` видаляє також акаунт n8n та workflow — тільки якщо свідомо хочеш повний reset.
