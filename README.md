# AI Task Assistant

Чат-ассистент для управления задачами с multi-agent оркестрацией (LangGraph), локальной RAG-базой методологий продуктивности и поддержкой cloud/local LLM.

**Рекомендуемое имя репозитория:** `ai-task-assistant`

---

## Содержание

1. [Репозиторий](#1-репозиторий)
2. [Запуск](#2-запуск)
3. [Архитектура](#3-архитектура)
4. [Примеры диалогов](#4-примеры-диалогов)
5. [Ответы на вопросы](#5-ответы-на-вопросы)

---

## 1. Репозиторий

### GitHub

```bash
git init
git add .
git commit -m "Initial commit: AI Task Assistant MVP"
git branch -M main
git remote add origin https://github.com/<username>/ai-task-assistant.git
git push -u origin main
```

Перед push убедитесь, что в репозиторий не попадают:

- `.env` (секреты)
- `backend/data/` (`app.db`, `kb_ingest_state.json`)
- `node_modules/`, `.venv/`, кэши

Шаблон переменных окружения — в `.env.example`.

### Архив (альтернатива)

Если сдача идёт архивом:

```bash
# Windows PowerShell — исключить runtime-артефакты
Compress-Archive -Path backend,frontend,knowledge_base,infra,docker-compose.yml,.env.example,.gitignore,README.md -DestinationPath ai-task-assistant.zip
```

В архив **не включать**: `.env`, `backend/data/`, `node_modules/`, `.venv/`.

---

## 2. Запуск

### Требования

- Docker Desktop (рекомендуется)
- NVIDIA GPU + драйвер (опционально, для ускорения Ollama)
- 8+ GB RAM (для локальной модели `llama3.1:8b`)

### Docker (рекомендуется)

```bash
# 1. Скопировать конфиг
copy .env.example .env          # Windows
# cp .env.example .env          # Linux/macOS

# 2. Запустить все сервисы
docker compose up --build -d

# 3. Дождаться загрузки модели Ollama (первый запуск может занять несколько минут)
docker compose logs -f ollama
```

**URL:**

| Сервис   | URL |
|----------|-----|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000/docs |
| Qdrant   | http://localhost:6333 |
| Ollama   | http://localhost:11434 |

При первом старте backend автоматически:

- создаёт SQLite-базу в `backend/data/`
- индексирует markdown-файлы из `knowledge_base/` в Qdrant (один раз, по fingerprint)

### Локальный запуск (без Docker)

**Backend:**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/macOS
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

**Qdrant и Ollama** должны быть доступны отдельно. В `.env` для локального режима:

```env
QDRANT_HOST=localhost
LLM_LOCAL_BASE_URL=http://localhost:11434/v1
LLM_LOCAL_MODEL=llama3.1:8b
OLLAMA_MODEL=llama3.1:8b
```

```bash
ollama pull llama3.1:8b
```

### Режимы LLM

| Режим | Переменные | Когда использовать |
|-------|------------|-------------------|
| **Local** (по умолчанию) | `LLM_MODE=local`, `LLM_LOCAL_*` | Локальная разработка, приватность |
| **Cloud API** | `LLM_MODE=api`, `LLM_API_KEY`, `LLM_API_MODEL` | Продакшен / лучшее качество NLU |
| **Fallback** | `LLM_ENABLE_FALLBACK=true` | Cloud падает → переключение на local |

### API

| Метод | Endpoint | Описание |
|-------|----------|----------|
| POST | `/api/chat` | Диалог с ассистентом |
| GET/POST/PATCH/DELETE | `/api/tasks` | CRUD задач |
| GET | `/api/sessions` | История чат-сессий |
| GET | `/api/knowledge/search?q=...` | Прямой поиск по базе знаний |

---

## 3. Архитектура

### Общая схема

```mermaid
flowchart LR
    User([Пользователь]) <--> FE[Frontend<br/>React + Vite]
    FE -->|POST /api/chat| BE[Backend<br/>FastAPI]
    BE --> G[LangGraph<br/>AgentRunner]
    G -->|chat_completion| OL[Ollama / Cloud LLM]
    G -->|tools| DB[(SQLite)]
    G -->|retrieve_knowledge| QD[(Qdrant)]
    KB[/knowledge_base/*.md/] -. ingest .-> QD
```

### Стек

| Слой | Технологии |
|------|------------|
| Frontend | React, Vite |
| Backend | FastAPI, SQLAlchemy, Pydantic |
| Оркестрация | LangGraph, LangChain Tools |
| Задачи / память | SQLite |
| RAG | Qdrant + sentence-transformers |
| LLM | Ollama (`llama3.1:8b`) или OpenAI-compatible API |
| Infra | Docker Compose |

### Структура backend/agents

```
backend/app/agents/
├── graph.py       # AgentRunner, сборка графа, маршрутизация
├── nodes.py       # Узлы графа (orchestrator, task, knowledge, …)
├── llm.py         # LLM-вызовы: NLU, команды, routing, critic
├── prompts.py     # Системные промпты
├── state.py       # AgentState (единый контракт состояния)
├── tools.py       # LangGraph tools (search_tasks, retrieve_knowledge)
├── utils.py       # JSON-парсинг, детерминированный critic
└── formatters.py  # Форматирование планов, CJK-guard, источники
```

### Схема агентов и их взаимодействие

Каждое сообщение пользователя проходит через **LangGraph**-граф. LLM принимает решения о маршрутизации и генерации команд; детерминированная логика используется только там, где нужна надёжность (парсинг дат, CJK-проверка, fallback-планы).

```mermaid
flowchart TD
    START([user_message]) --> O[orchestrator<br/>NLU: intent, entities, route]
    O --> DP[date_parser<br/>normalize_datetime_tool]
    DP --> TR[target_resolver<br/>search_tasks + LLM ranker]

    TR -->|task| T[task agent<br/>create / list / update / delete]
    TR -->|knowledge| K[knowledge agent<br/>RAG retrieve]
    TR -->|planning| P[planning agent<br/>day / week / methodology]
    TR -->|fallback| C

    T -->|critic| C[critic<br/>детерм. + LLM validation]
    T -->|planning| P
    T -. parallel .-> K
    T -. parallel .-> P
    K -->|planning or critic| P
    K --> C
    P --> C

    C --> HL{human_loop<br/>нужно уточнение?}
    HL -->|да| M[memory]
    HL -->|нет| R[response builder]
    R --> M --> END([ChatResponse])
```

#### Роли узлов

| Узел | Ответственность |
|------|-----------------|
| **orchestrator** | NLU через LLM: `intent`, `entities`, `route`, `confidence`. Retry при `unknown`. |
| **date_parser** | Нормализация относительных дат («завтра», «в пятницу вечером») через `normalize_datetime_tool`. |
| **target_resolver** | Поиск задачи для update/delete: позиция, память сессии, semantic search, LLM ranker. |
| **task** | Исполнение CRUD. Команда генерируется LLM (`TaskAgentCommand`), выполнение — детерминированное. |
| **knowledge** | LLM формирует retrieval query → `retrieve_knowledge_tool` → чанки + источники. |
| **planning** | План дня/недели, применение методологий (Eisenhower, GTD и др.). |
| **critic** | Проверка качества: CJK, пустой patch, missing task_id, low confidence. |
| **human_loop** | Решение об уточняющем вопросе; формирование clarification message. |
| **response** | Финальный текст ответа; fallback для планов; footer с источниками RAG. |
| **memory** | Краткосрочная память сессии (recent messages, pending clarification). |

#### LangGraph Tools

| Tool | Назначение |
|------|------------|
| `normalize_datetime_tool` | Относительные даты → ISO 8601 (детерминированный парсер + LLM fallback) |
| `search_tasks_tool` | Semantic search задач по title |
| `retrieve_knowledge_tool` | Top-k retrieval из Qdrant |

#### Поток данных (один запрос)

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant G as LangGraph
    participant LLM as Ollama
    participant T as Tools
    participant DB as SQLite / Qdrant

    U->>API: POST /api/chat
    API->>G: AgentState
    G->>LLM: NLU prompt
    LLM-->>G: intent, entities, route
    G->>T: normalize_datetime (если нужно)
    G->>T: search_tasks (если update/delete)
    G->>LLM: task/knowledge/planning commands
    G->>DB: CRUD / retrieval
    G->>LLM: critic + response
    LLM-->>G: final message
    G-->>API: FinalResponse
    API-->>U: JSON
```

---

## 4. Примеры диалогов

### 1. Создание задачи с относительной датой

```
Пользователь: Создай задачу «Залить репозиторий на git» на следующую пятницу в 15:00, приоритет — высокий
Ассистент:    Добавил задачу «Залить репозиторий на git». Дедлайн: 30 мая, 15:00. Приоритет: high.
```

### 2. Список задач на сегодня

```
Пользователь: Какие задачи на сегодня?
Ассистент:    На сегодня:
              - Подготовить презентацию — до 25 мая, 18:00 — высокий приоритет
              - Сходить в университет — до 25 мая, 10:00
```

### 3. Обновление задачи

```
Пользователь: У задачи «сходить в университет» поменяй приоритет на high
Ассистент:    Обновил задачу «сходить в университет». Приоритет: high.
```

### 4. Удаление с уточнением

```
Пользователь: Удали задачу про презентацию
Ассистент:    Уточните, какую задачу выбрать:
              1. Подготовить презентацию
              2. Презентация для клиента
Пользователь: Первую
Ассистент:    Задача «Подготовить презентацию» удалена.
```

### 5. План на день

```
Пользователь: План на день
Ассистент:    План на день:
              В фокусе:
              - Подготовить презентацию — до 25 мая, 18:00 — высокий приоритет
              - Сходить в университет — до 25 мая, 10:00
              Можно отложить:
              - Купить продукты
              Логика: Высокоприоритетные задачи с ближайшими дедлайнами в фокусе.
```

### 6. План на неделю

```
Пользователь: Покажи на неделю
Ассистент:    План на неделю:

              Понедельник:
              - Сходить в университет — до 25 мая, 10:00

              Пятница:
              - Залить репозиторий на git — до 30 мая, 15:00 — высокий приоритет

              Без дедлайна:
              - Разобрать почту
```

### 7. Вопрос по методологии (RAG)

```
Пользователь: Как оценивать задачи по сложности в Pomodoro?
Ассистент:    Для оценки задач по сложности в Pomodoro используйте шкалу:
              - лёгкая: 1–2 pomodoro
              - средняя: 3–4 pomodoro
              - сложная: 5+ pomodoro с разбивкой на подзадачи

              Источник: pomodoro.md
```

### 8. Календарный вопрос

```
Пользователь: Какая дата завтра?
Ассистент:    Завтра будет понедельник, 26 мая 2026 года.
```

### 9. Применение методологии

```
Пользователь: Разложи мои задачи по матрице Эйзенхауэра
Ассистент:    [Группировка задач по квадрантам urgent/important на основе текущего списка]
```

### 10. Неоднозначный запрос

```
Пользователь: Перенеси встречу
Ассистент:    Не удалось однозначно найти задачу. Уточните название или номер из списка.
```

---

## 5. Ответы на вопросы

### Какие архитектурные решения приняли и почему?

1. **LLM-first оркестрация вместо rule-based if/else.**  
   NLU, маршрутизация, генерация команд и ответов идут через LLM. Это даёт гибкость при естественных формулировках («перенеси первую», «что важного сегодня») без разрастания экспертной системы.

2. **LangGraph как оркестратор.**  
   Граф явно описывает пайплайн: NLU → date → target → agent → critic → response. Состояние (`AgentState`) типизировано через Pydantic. Узлы можно тестировать и расширять независимо.

3. **Гибрид LLM + детерминизм.**  
   LLM принимает решения там, где нужна интерпретация текста. Детерминированная логика — там, где нужна надёжность: парсинг русских относительных дат, CJK-guard, fallback-тексты планов, валидация patch.

4. **LangGraph Tools для side-effects.**  
   `normalize_datetime_tool`, `search_tasks_tool`, `retrieve_knowledge_tool` — LLM выбирает и вызывает tools, а не эмулирует их в промпте.

5. **SQLite + Qdrant.**  
   SQLite — простое персистентное хранилище задач и истории без лишней инфраструктуры. Qdrant — отдельный vector store для semantic search по методологиям.

6. **Единый LLMInterface (cloud + local).**  
   Один контракт для Ollama и OpenAI-compatible API. Fallback при недоступности cloud.

7. **Docker Compose.**  
   Backend, frontend, Qdrant и Ollama (с GPU) поднимаются одной командой. Volumes для hot-reload на Windows.

---

### Какой состав агентов выбрали и почему именно такой?

| Агент / узел | Зачем |
|--------------|-------|
| **Orchestrator (NLU)** | Единая точка входа: понимает intent и направляет запрос. Без него каждый агент должен был бы сам классифицировать сообщение. |
| **Date Parser** | Даты — отдельная сложная задача. Выделен в узел с dedicated tool, чтобы не смешивать с CRUD и не доверять LLM «завтра» = сегодня. |
| **Target Resolver** | Update/delete требуют найти конкретную задачу. Отдельный узел: search + LLM ranker + position references («первая», «последняя»). |
| **Task Agent** | Исполнитель CRUD. LLM генерирует `TaskAgentCommand`, код выполняет — separation of planning and execution. |
| **Knowledge Agent** | RAG по методологиям. Изолирован от task agent: разные источники данных и форматы ответа. |
| **Planning Agent** | План дня/недели и применение методологий. Требует списка задач + предпочтений пользователя. |
| **Critic** | Контроль качества перед ответом: галлюцинации, пустые patch, non-Russian text, missing task_id. |
| **Human-in-the-loop** | Явное уточнение при ambiguity вместо silent wrong action. |
| **Response Builder** | Единый стиль ответа, источники RAG, fallback при сбое LLM. |
| **Memory** | Краткосрочный контекст сессии: recent messages, pending clarification, last shown tasks. |

Параллельные ветки (`Send`) для `apply_methodology`: одновременно knowledge (контекст методологии) + planning (раскладка задач).

---

### Как организована база знаний по методологиям и почему именно так?

**Формат:** markdown-файлы в `knowledge_base/`:

- `pomodoro.md`
- `gtd.md`
- `eisenhower_matrix.md`
- `time_blocking.md`
- `prioritization.md`
- `dealing_with_overload.md`

**Ingest pipeline:**

1. При старте backend читает все `*.md`.
2. Текст режется на чанки (~450 символов, по абзацам).
3. Эмбеддинги: `sentence-transformers/all-MiniLM-L6-v2` (384 dim).
4. Векторы upsert в Qdrant с payload: `source`, `methodology`, `text`, `chunkIndex`.
5. Fingerprint (hash файлов + модель + chunk_size) сохраняется в `kb_ingest_state.json` — повторный ingest только при изменении KB.

**Retrieval:**

- LLM формирует короткий retrieval query (не полный вопрос пользователя).
- Top-k search в Qdrant, фильтрация по min_score.
- Источники (`pomodoro.md` и т.д.) добавляются в footer ответа.

**Почему так:**

- Markdown — простой формат для редактирования и версионирования в git.
- Qdrant — production-ready vector DB с фильтрами и REST API.
- sentence-transformers — лёгкая локальная модель без зависимости от Ollama embeddings.
- One-time ingest — быстрый перезапуск без переиндексации на каждый restart.
- Отдельные файлы по методологии — прозрачная атрибуция источников в ответах.

---

### Что сделали бы по-другому при большем времени?

1. **Автотесты** — unit-тесты на date parser, target resolver, critic; integration-тесты на ключевые диалоги из раздела 4.
2. **Observability** — LangSmith / OpenTelemetry tracing по узлам графа, метрики latency и token usage.
3. **Streaming UX** — полноценный SSE/streaming ответов в frontend (backend уже имеет `run_stream`).
4. **Улучшение RAG** — hybrid search (BM25 + vector), reranker, chunk overlap, metadata filters по methodology.
5. **Multi-user auth** — сейчас `userId` передаётся клиентом; нужна аутентификация и изоляция данных.
6. **Evaluation pipeline** — golden dataset диалогов + автоматическая оценка intent accuracy и response quality.
7. **Миграции БД** — Alembic вместо implicit schema creation.
8. **CI/CD** — GitHub Actions: lint, test, docker build на каждый PR.

---

### Сколько часов ушло на задачу?

**≈ 95 часов** (оценка автора)

| Этап | Часы |
|------|------|
| Проектирование и дизайн-документ | ~8 |
| Backend: API, модели, SQLite | ~12 |
| LangGraph: агенты, state, tools, prompts | ~25 |
| RAG: ingest, Qdrant, knowledge base | ~10 |
| Frontend: чат, задачи, сессии | ~15 |
| Docker, Ollama GPU, инфра | ~8 |
| Отладка NLU, дат, RAG, critic | ~12 |
| Рефакторинг (LLM-first, split graph.py) | ~5 |

---

## Структура проекта

```
.
├── backend/           # FastAPI, agents, services
├── frontend/          # React + Vite
├── knowledge_base/    # Markdown методологий
├── infra/ollama/      # Dockerfile + init script для Ollama
├── docker-compose.yml
├── .env.example
└── README.md
```

## Лицензия

MIT (или уточните при публикации репозитория).
