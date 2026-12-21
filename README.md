# ИртышДевелопмент CRM

Отдельный исходный код B2B-платформы для работы с объектами недвижимости, каталогом, бронированиями, фиксациями клиентов, сделками и аналитикой.

## Состав

- `artifacts/irtyshdev-crm` — React/Vite интерфейс и FastAPI backend.
- `lib/api-client-react` — сгенерированный TypeScript-клиент CRM API.
- `lib/api-spec/openapi.yaml` — OpenAPI-контракт.

Репозиторий содержит демонстрационные данные и демонстрационный вход. Не загружайте сюда персональные данные клиентов и реальные секреты. Для production задайте отдельные `SESSION_SECRET` и `DEMO_PASSWORD`, включите `CRM_ENV=production` и настройте личные учётные записи.

## Запуск интерфейса

Нужны Node.js и pnpm. Из корня репозитория:

```sh
pnpm install
pnpm run dev:web
```

Vite откроется на `http://localhost:25297/irtyshdev-crm/`. Для локальных запросов API команда использует `CRM_API_URL=http://127.0.0.1:25298`.

## Запуск API

Нужен доступный PostgreSQL и переменная `DATABASE_URL`.

```sh
cd artifacts/irtyshdev-crm/backend
python -m pip install -r requirements.txt
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE'
export SESSION_SECRET='replace-with-a-long-random-secret'
export DEMO_PASSWORD='replace-with-a-unique-password'
python -m uvicorn app.main:app --host 0.0.0.0 --port 25298
```

При первом старте создаются CRM-таблицы с префиксом `crm_` и демонстрационные записи. Локальные загрузки файлов хранятся в `backend/uploads/`; для постоянного хранения настройте S3-совместимое хранилище.

Второй терминал из корня репозитория:

```sh
pnpm run dev:web
```

## Демо-вход

Выберите роль на `/login`. Демо-пароль в локальном preview — `DemoOmsk2026!` для ролей администратора, менеджера и риелтора. Это не production-аутентификация.

## Проверки и сборка

```sh
pnpm run typecheck
pnpm run build:web
```

Сборка фронтенда рассчитана на путь `/irtyshdev-crm/`, как в предпросмотре артефакта. Для размещения в корне домена задайте `BASE_PATH=/` и соответствующий `PORT` для команды сборки.

Автоматическая публикация или GitHub Actions в репозитории не настроены.
