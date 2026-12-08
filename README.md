# Ren'Py Scenario Generator

Система, ориентированная на данные (data-driven), для генерации интерактивных сценариев Ren'Py.
Система ведёт «дугу» персонажа (арка) от первой встречи до финала, разбивая её на
события с ветвлениями, порогами состояния и bottleneck-точками, после чего
генерирует `.rpy`-файлы, компилирует их в `.rpyc`, пакует в `.rpa` и distribution zip.

Помимо пайплайна генерации существует **операторская консоль** (Flask-приложение) —
полноценный UI для контроля процесса: заморозка/разморозка фаз, перегенерация,
выбор CDA/жанра, одобрение bottleneck'ов, интерактивные графы мира, дуги и
«четырехугольника», журнал аудита.

## Структура проекта

```
C:\atonar
├── agents/                  # Агенты пайплайна (M0–M10)
│   ├── __init__.py          # Базовый класс Agent: prompt() + generate()
│   ├── agent_0_semantic_advisor.py   # P0 — онтология/CDA/controlling idea/жанры (state_schema.json)
│   ├── agent_1_character_designer.py # P3 — карточка персонажа (character_card.json)
│   ├── agent_2_world_designer.py     # P2 — мир, комнаты, граф (world.json)
│   ├── agent_3_arc_planner.py        # P4 — план дуги (arc_plan.json)
│   ├── agent_4_event_generator.py    # P5 — тела событий + контракты (*.rpy, *_contract.json)
│   ├── agent_5_branch_expander.py    # P6 — ветвления (*_branches.rpy)
│   ├── agent_6_trigger_generator.py  # P7 — триггеры (triggers.rpy)
│   ├── agent_7_saliency_ranker.py    # P7 — ранжирование значимости триггеров
│   ├── agent_8_consistency_auditor.py# P8 — аудит согласованности
│   ├── agent_9_translator.py         # P9 — перевод std → std_ru
│   └── agent_10_builder.py           # P10 — компиляция .rpyc + упаковка .rpa/zip
├── console/                 # Операторская консоль (Flask)
│   ├── app.py               # Роуты, API, движок перегенерации по фазам
│   ├── state.py             # Модель состояний фаз + audit_log.jsonl
│   └── templates/           # HTML-шаблоны: base/pipeline/phase/audit
├── engine/                  # Движок Ren'Py для E2E-симуляции
│   ├── engine.rpy
│   └── init_store_variables.rpy
├── schemas/                 # JSON-схемы артефактов (валидация через jsonschema)
│   ├── arc_plan.json
│   ├── character_card.json
│   ├── config_vector.json
│   ├── event_body_contract.json
│   ├── state_schema.json
│   └── world.json
├── tests/                   # Тесты и утилиты
│   ├── e2e_run.py           # Полный E2E: M4→M10 + все валидаторы + симуляция движка
│   ├── test_console.py      # Acceptance-тесты консоли (69 проверок)
│   ├── test_engine.py       # Тесты движка Ren'Py
│   ├── test_auditor.py      # Тесты аудитора согласованности
│   ├── test_translator.py   # Тесты переводчика
│   ├── test_triggers.py     # Тесты триггеров
│   ├── check_rpy_syntax.py  # Синтаксическая проверка .rpy
│   ├── check_saliency.py    # Проверка монотонности ранжирования
│   ├── verify_glossary.py   # Проверка глоссария
│   ├── run_pipeline.py      # Удобный запуск: перегенерация от M4 (event generator)
│   └── ...                  # Прочие probe/analyze/fix-скрипты разработки
├── ci/run_ci.sh             # CI: schema_linter --all
├── out/                     # Артефакты (см. ниже)
└── .gitignore
```

## Фазы пайплайна (M0–M10)

| Фаза | Агент | Вход | Выход (артефакт) |
|------|-------|------|------------------|
| 0 | SemanticAdvisor | — | `out/data/state_schema.json` |
| 1 | — (config_vector) | — | `out/data/config_vector.json` |
| 2 | WorldDesigner | config_vector | `out/data/world.json` |
| 3 | CharacterDesigner | config_vector + world | `out/data/character_card.json` |
| 4 | ArcPlanner | character_card + config_vector + world | `out/data/arc_plan.json` |
| 5 | EventGenerator | arc_plan + character_card + config | `out/std/characters/eve/events/*.rpy` + `*_contract.json` |
| 6 | BranchExpander | события с ветвлениями | `out/std/characters/eve/events/*_branches.rpy` |
| 7 | TriggerGenerator + SaliencyRanker | события | `out/std/characters/eve/triggers.rpy` |
| 8 | ConsistencyAuditor (+ Validator v2) | arc_plan + std | отчёт аудита |
| 9 | Translator | std/*.rpy + glossary | `out/std_ru/...` (234 строки диалога переведено) |
| 10 | Builder | все .rpy | `out/build/std.rpa`, `std_distribution.zip`, `.rpyc` артефакты |

**Ключевой принцип:** агенты не изобретают семантические решения (CDA, controlling idea,
жанр, тип дуги, бюджет) — эти значения задаются в `config_vector.json` человеком и
потребляются агентами.

**LLM-слой (`agents/llm_client.py`):** каждый агент вызывает `generate_with_fallback(prompt, schema, fallback)`.
Если задан `LLM_API_KEY` (и `LLM_BASE_URL`, `LLM_MODEL`), промпт отправляется модели, ответ
парсится как JSON и валидируется против JSON-схемы; при ошибке — цикл self-repair (до 3 попыток).
Без `LLM_API_KEY` агент детерминированно возвращает `fallback` — valid-черновик, который
используется для валидации фреймворка (валидаторы, консоль, E2E). То есть **по умолчанию LLM не
вызывается**, `generate()` даёт детерминированный результат; при наличии ключа он заменяется на
генерацию моделью.

## Артефакты (out/)

```
out/data/
├── state_schema.json        # P0: онтология состояния
├── config_vector.json       # CDA, controlling idea, жанр, тип взаимодействия
├── world.json               # P2: комнаты и граф мира
├── character_card.json      # P3: персонаж (eve), шаги истории, оппоненты
├── arc_plan.json            # P4: план дуги (текущий артефакт — 7 событий, bottleneck [3,5])
├── glossary.json            # 27 записей для перевода
out/std/characters/eve/
├── events/*.rpy             # тела событий (7 файлов)
├── events/*_contract.json   # контракты событий (7)
├── events/*_branches.rpy    # ветвления (2 события с ветвлением: EVE_EVENT_2, EVE_EVENT_4)
└── triggers.rpy             # триггеры для всех 7 событий
out/std_ru/                  # перевод
out/build/                   # std.rpa, std_distribution.zip, .rpyc артефакты
out/metrics.json             # метрики (path_count=729, node_count=18, all_green)
out/console_state.json       # состояние фаз консоли (пишет только консоль)
out/audit_log.jsonl          # журнал действий оператора (пишет только консоль)
```

## Как запускать

### 1. Пайплайн генерации (от M4)

```bash
python tests/run_pipeline.py
```

Перегенерирует события (event generator) и далее по цепочке.

### 2. Полный E2E (M4→M10 + все валидаторы + симуляция движка)

```bash
python -m tests.e2e_run
```

Фазы: A) перегенерация пайплайна, B) валидаторы v1/v2 + schema linter + синтаксис .rpy +
аудитор + saliency + translator, C) E2E-симуляция на персонаже eve, D) метрики.

**Что такое «E2E» здесь:** пайплайн действительно перегенерируется (не фикстура), а движок —
это **выполнение Python-логики `engine/engine.rpy`** с заглушкой модуля `renpy` (`_FakeRenpy`),
то есть симуляция состояния/триггеров по коду, а не полный рантайм Ren'Py. Это честная
динамическая проверка логического слоя; полноценный запуск `renpy.sh` в CI не включён.
Успех: `RESULT: PASS — full pipeline (M4->M10) regenerated, all validators green, E2E engine sim ok.`

### 3. Операторская консоль

```bash
python -m console.app
```

Запускает Flask на `127.0.0.1:5000`. Открывается в браузере:
`http://127.0.0.1:5000/pipeline`.

### 4. Тесты консоли (требует запущенной консоли на порту 5000)

```bash
python tests/test_console.py
```

69 acceptance-проверок: роутинг всех экранов, заморозка/разморозка, stale-каскад,
блокировка freeze при stale, отсутствие редактора `.rpy` на всех экранах, интерактивные
графы (zoom/pan), список событий, аудит, ветвления, триггеры, перевод, reject→root,
кнопки перегенерации, regenerate по фазе, select-cda, approve-bottlenecks, cascade-regenerate.

### 5. CI (schema lint)

```bash
bash ci/run_ci.sh
```

## Операторская консоль — как работать

Консоль **читает артефакты** из `out/data/` и `out/std/`, а пишет только
`out/console_state.json` и `out/audit_log.jsonl`. Перегенерация вызывает тех же
агентов, что и CLI-пайплайн (в процессе Flask для P0–P5, subprocess для P6–P10).

### Экраны

| URL | Что показывает |
|-----|----------------|
| `/pipeline` | Обзор пайплайна: статусы фаз, stale-каскад, кнопки «Перегенерировать» и «Перегенерировать все stale», журнал аудита (последние 20) |
| `/phase/<pid>` | Экран конкретной фазы с данными и действиями |
| `/audit` | Полный журнал аудита с фильтром по действию и фазе |

### Модель состояний фаз

Статусы: `draft → generated → validated → frozen → rejected/stale`.

- **freeze** — только человек; блокируется на уровне API (не только в UI):
  - фаза 4: блокируется при любом red **или** yellow в Validator v1;
  - фаза 8: блокируется только при red-дефектах (yellow допустим);
  - остальные фазы: блокируются при любом red check.
- **unfreeze** — требует непустой текстовый `reason` (иначе 409). Разморозка фазы N
  автоматически помечает все M > N как `stale` с причиной `unfrozen phase N at <ts>`.
- **stale → draft** — только после перегенерации.

### Действия оператора из UI

| Кнопка / элемент | Экран | API | Что делает |
|------------------|-------|-----|------------|
| «Перегенерировать» | `/phase/<pid>`, таблица в `/pipeline` | `POST /api/regenerate/<pid>` | Запускает агента фазы; агент сам пишет артефакт; фаза → `draft`; запись в audit log |
| «Перегенерировать все stale» | `/pipeline` | `POST /api/regenerate-stale` | Каскад: перегенерирует все stale-фазы по возрастанию id |
| «Применить выбор» (CDA) | `/phase/1` | `POST /api/select-cda` | Пишет `P1.1`, `P1.2`, `P4.1`, `P4.2`, `P4.3` в `config_vector.json` из кандидатов SemanticAdvisor |
| «Одобрить bottleneck'ы» | `/phase/4` | `POST /api/approve-bottlenecks/4` | Сохраняет список одобренных bottleneck-ids в `console_state.json` |
| «Заморозить» / «Разморозить» | `/phase/<pid>` | `POST /api/freeze/<pid>`, `POST /api/unfreeze/<pid>` | Заморозка/разморозка с stale-каскадом; unfreeze требует reason |
| «Одобрить» событие | `/phase/5` | `POST /api/approve-event/<event_id>` | Одобрение события |
| «Отклонить → P4» | `/phase/5` | `POST /api/reject-to-root/<event_id>/<root_phase>` | Откат к корневой фазе (разморозка) |

### API консоли (полный список роутов)

```
GET  /                          # → /pipeline
GET  /pipeline                  # обзор пайплайна
GET  /phase/<int:pid>           # экран фазы
GET  /audit                     # журнал аудита
POST /api/freeze/<int:pid>      # заморозка
POST /api/unfreeze/<int:pid>    # разморозка (reason обязателен)
POST /api/approve-event/<event_id>   # одобрение события
POST /api/reject-to-root/<event_id>/<root_phase>  # откат к корню
GET  /api/phase/<int:pid>       # данные фазы (JSON)
GET  /api/validator_v1          # результат Validator v1 (JSON)
POST /api/build                 # запуск builder
POST /api/smoke-test            # smoke-тест
POST /api/regenerate/<int:pid>  # перегенерация конкретной фазы
POST /api/regenerate-stale      # перегенерация всех stale
POST /api/select-cda            # выбор CDA / controlling idea / жанра
POST /api/approve-bottlenecks/<int:pid>  # одобрение bottleneck'ов
```

### Интерактивные графы (Spec §6.5)

- **Фаза 2 (мир):** SVG-граф комнат с zoom/pan, клик по узлу → панель деталей.
- **Фаза 3 (Four-Corner):** SVG-граф оппонентов и конфликтов.
- **Фаза 4 (дуга):** SVG-граф событий с раскладкой по слоям (линейная цепь по центру,
  ветвящиеся события выше неё, merge-рёбра — дашеваные дуги). Цвет = тип узла
  (синий = bottleneck/линейный, красный = финал), форма = тип узла (ромб = bottleneck,
  двойная рамка = финал, круг = линейный), размер = out-degree, **красный обвод = нарушение
  Validator v1** (парсится из отчёта валидатора). Zoom/pan, клик по узлу → детали.
  Требование: до 50 узлов / 150 рёбер рендерится <200 мс (см. `tests/bench_arc_graph.js`).

### Ограничение «без редактора .rpy» (Spec §6.4)

На ни одном экране нет `<textarea>` с `.rpy`-контентом, нет синтаксической подсветки
и кнопки «save file». Оператор одобряет/отклоняет события, а не редактирует текст.

## Валидаторы

| Валидатор | Файл | Проверяет |
|-----------|------|-----------|
| Validator v1 | `validator/validator_v1.py` | Структура дуги: path_count, node_count, time_cave_paths_at_depth, branch_cost_ratio |
| Validator v2 | `validator/validator_v2.py` | Согласованность событий и триггеров |
| Schema linter | `validator/schema_linter.py` | Все артефакты против JSON-схем (`--all`) |

## Метрики (out/metrics.json)

```json
{
  "total_events": 7,
  "registered_triggers": 7,
  "combinatorial_cost": { "path_count": 9, "node_count": 7, "branch_cost_ratio": 0.0703 },
  "all_events_reachable": true,
  "rpyc_artifacts": 10,
  "rpa_exists": true,
  "distribution_zip_exists": true,
  "saliency_min": 940.0,
  "saliency_max": 1000.0,
  "glossary_entries": 27,
  "all_green": true
}
```

## Текущее состояние

- Пайплайн M0–M10: зелёный (все валидаторы PASS, schema linter OK, E2E-симуляция OK).
- Консоль: 69 acceptance-проверок проходят.
- Артефакты: 7 событий, 2 bottleneck ([3,5]), 10 .rpyc, std.rpa + std_distribution.zip собраны.
- LLM по умолчанию не вызывается (детерминированные fallback-черновики); при заданном `LLM_API_KEY`
  агенты генерируют артефакты моделью с JSON-парсингом, валидацией по схеме и retry self-repair.

## Зависимости

- Python 3.12 (bundled runtime)
- Flask 3.1.3, Jinja2 3.1.6, jsonschema 4.26.0
- Ren'Py (для компиляции .rpyc и E2E-симуляции)
