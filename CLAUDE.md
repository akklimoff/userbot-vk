# userbot-vk

Юзербот ВКонтакте: выполняет команды из сообщений от лица владельца аккаунта по user-токену через свой User Long Poll.
Самостоятельный сервис — со своими токенами (`VK_TOKEN`, `VK_TOKENS`), без зависимостей от vk-bot и vk-mcp.

## Архитектура

- `userbot/vk.py` — единственный модуль, знающий про `vk_api`, `userbot/rewriter.py` — про `anthropic`; внешних
  программ бот не запускает. Эти правила проверяет `tests/test_boundaries.py`; остальное тестируется без сети.
- `main.py` — по аккаунту на каждый токен (`VK_TOKEN` + `VK_TOKENS`): свой поток с long poll и переподключением,
  свои `VkClient`, `Store`, `Router` и `ThreadPoolExecutor`.
  Упавший поток аккаунта завершает процесс (`os._exit(1)`), чтобы Docker перезапустил контейнер.
  Команды других своих аккаунтов роутер пропускает (`Router.from_other_account`), иначе в общей беседе ответят все.
  Каждое событие — в `ThreadPoolExecutor`. Полное сообщение (`messages.getById`) читается, только если первое
  слово — команда, автор в игноре, антибан нашёл мат или включён `LOG_MESSAGES`: vk_api пропускает все запросы токена
  через одну блокировку (~3 в секунду). Правки сообщений (MESSAGE_EDIT) идут только в антибан и команд не запускают.
  `router.py` — фильтры (игнор, `/disable`) и выбор команды.
- `automation.py` — второй поток каждого аккаунта (`Autopilot`): раз в `TICK_SECONDS` смотрит флаги в `Store`, которые
  переключают `commands/auto.py`, и делает автоприём, автоотписку, автоочистку друзей и вечный онлайн. С друзьями —
  не больше `ACTIONS_PER_RUN` действий за заход с паузами; на `vk.Throttled` (капча, флуд-контроль) вся автоматика
  встаёт на `THROTTLED_PAUSE`: иначе VK ограничит аккаунт.
- `antiban.py` — антибан (флаг `antiban` в `Store`, команда `/антибан`): своё сообщение владельца в беседе
  (`peer_id` > 2e9, `from_id` — сам аккаунт, первое слово не команда), в котором `censor.clean` по тексту из long
  poll нашёл мат, правится `VkClient.replace_text` в то же без мата. С `ANTHROPIC_API_KEY` текст переписывает
  `rewriter.py`, иначе и при негодном ответе — замена словарём. Вложения передаются заново; сообщение с тем, что
  заново не прикрепить (стикер, голосовое, геометка и т. п.), не правится.
- `commands/*` — команды как `Command(names, run, description, access)`, собраны в `commands.COMMANDS`;
  `/help` строится по этому списку. `access` — `PUBLIC` (все), `TRUSTED` (владелец и доверенные из
  `/trust`), `OWNER` (только владелец: управление доверием). `context.py` — `Context` команды; `ctx.fail()` сообщает
  об ошибке и прерывает команду через `Abort`.
- `store.py` — настройки аккаунта в `state/<id>.json` (том `state`): каждая операция под блокировкой и с атомарной
  записью. Сохранённые голосовые — документы VK самого аккаунта: чужому аккаунту их не отправить. Ключи
  совместимы со старыми версиями: `ignore`, `disabled`, `saved_audio`; доверенные — `trusted`.
- `library.py` — файлы сохранённых голосовых: `saved/<id аккаунта>/<название>.ogg` (bind-mount `./saved`, в
  `.gitignore`). Это копия звука; отправляет `/гс` по ссылке на документ VK из `Store`. Кружочки VK скачать не даёт —
  у них файлов нет. Админы (`TRUSTED_IDS`) через `/гс <аккаунт> <название>` отправляют сохранённое других аккаунтов
  процесса (`Shelf` каждого — в общем словаре `shelves`): чужое голосовое загружается заново из файла, потому что
  документ другого аккаунта VK не отправит.

Инварианты:
- Временные файлы команды — только в её собственном `tempfile.TemporaryDirectory()`.
- Чужие команды ограничены `RateLimit` и очередью `STRANGER_BACKLOG` в `main.Dispatcher`; владелец и доверенные
  идут без лимитов. HTTP-запросы vk_api — через `TimeoutSession`: без таймаута зависшее соединение держит общую
  блокировку vk_api.
- Доверенный не может заигнорировать другого доверенного — иначе он обходит правило «доверием управляет только
  владелец».
- Id из `TRUSTED_IDS` — доверенные у всех аккаунтов: при старте дописываются в доверенные и убираются из игнора;
  `/недовер` и `/игнор` их не трогают даже у владельца.
- Бот не исполняет свои же сообщения: `VkClient.send` запоминает `random_id` до отправки, и такие события
  отбрасываются и в `Dispatcher`, и в роутере. Дополнительно все исходящие тексты идут через `Context.post`:
  текст в том виде, в каком его покажет VK (`context.as_shown`: сущности раскрыты, `<br>`, без символов Cf), не
  должен проходить `safety.looks_like_command` или начинаться с команды бота — иначе vk-bot на том же
  аккаунте примет его за команду владельца.
  Набор слов повторяет `vk-mcp/common/commands.py`.
- В чате после команды остаётся только её результат (`ctx.post`/`ctx.result`): команда удаляется роутером
  (`Context.delete`: чужое сообщение VK удаляет у всех только админу беседы — тогда только у владельца, без отчёта об
  этом), а текстовые ответы (`ctx.answer`/`ctx.done`/`ctx.fail`) уходят в личку автору (`Context.report`, peer =
  `from_id`; владельцу — «Избранное»; посторонним — только если команда и так пришла в личку, иначе аккаунт
  ловит ограничения VK за спам). Владельцу об успехе (`ctx.done`) не пишем — только списки и ошибки. Отчёт бот удаляет через
  5 минут сам (`later.run_later`): `expire_ttl` в «Избранном» VK не принимает. В отчётах
  нет разметки `[id…|…]`: тег владельца в его «Избранном» будит других ботов аккаунта.
- Порты не публикуются: бот только сам ходит в VK. Соседние проекты на хосте: vk-bot (без портов), vk-mcp (443).
  У compose явное `name: userbot-vk`, поэтому сеть и том свои. Контейнер read-only: писать можно только в том
  `state`, папку `saved` и tmpfs `/tmp`.
- Тексты сообщений не логируются, пока не включён `LOG_MESSAGES`; антибан не логирует их никогда, и у ошибок
  модели и правки пишет только класс исключения.
- В Anthropic уходят только сообщения владельца в беседах, где словарь уже нашёл мат, и только при включённом
  антибане и заданном ключе. Ответ модели недоверенный: применяется, только если в нём нет мата по словарю, он не
  похож на команду, не длиннее предела и сохраняет нетронутые словарём слова (`antiban.is_rewrite_of`).
- Применённый антибаном текст всегда проходит `clean(text) is None`, поэтому его же правка, вернувшаяся событием,
  второй раз не правится. Новый текст проходит ту же проверку `context.is_command_like`, что и `Context.post`.

## Команды

- Тесты: `.venv/bin/pytest`
- Локальный запуск: `.venv/bin/python -m userbot.main` (нужен `.env` с `VK_TOKEN`)
- Деплой: `docker compose up -d --build` (настройки живут в томе `state`)
- Статья для пользователей: `scripts/push_article.sh` — заливает `docs/article.md` в статью паблика club242598887
  (токен владельца паблика — в `.article.env`, он в `.gitignore`; в коммиты и тексты не попадает).

## Статья для пользователей

- `docs/article.md` — единственный источник статьи с командами в паблике (рядом статья vk-bot из его репозитория).
  Изменилась команда, синоним, доступ, лимит или поведение, видимое пользователю, — в том же изменении правь статью и
  запускай `scripts/push_article.sh`. Тексты в статье сверяй с кодом, а не с памятью.
- VK понимает только часть markdown: `#`/`##`/`###`, `**жирный**` (перед ним пробел или начало строки, не `(`; после —
  не `;`), `_курсив_` (подчёркивание внутри слова его ломает, `\_` не экранирует), `~~зачёркнутый~~`, ссылки,
  `> цитата` и `>> цитата` (следующие строки продолжают её без `>`, жирный внутри теряется), список — `* ` в первой
  строке, дальше каждая строка — пункт. Нумерованных списков, кода и таблиц нет — их заменяют абзацы, `>>` и списки.
- Публикацию в разделе «Статьи» паблика API не делает — это одна кнопка в редакторе VK.

## Mandatory project rules (keep in sync with AGENTS.md / CLAUDE.md)

1. CLAUDE.md holds only foundational, durable knowledge about this repo: architecture and invariants,
   build/run/test/deploy commands, mandatory conventions and prohibitions, non-obvious environment quirks.
   It is not a changelog and not a description of the code.
   Update it ONLY when: architecture or module boundaries change; build/run/test/deploy commands change;
   a mandatory convention or prohibition is added or removed; or something already written became wrong.
   Do NOT touch it for: bugfixes, refactors that keep the contract, ordinary new functions/files/tests,
   renames, style changes, or one-off details of the current task.
   If a change does not clear that bar, skip it silently — do not ask, do not add it "just in case".
2. If CLAUDE.md is changed (per rule 1), mirror the same change into AGENTS.md, and vice versa.
   This rule alone is never a reason to edit either file.
3. Address the user as "Актан" / "Aktan" in every response.
4. Do not leave comments in code by default — let names and structure carry the meaning.
   Write a comment ONLY when it answers a "why" that is not visible in the code: a workaround for an
   external bug, a protocol or third-party requirement, a non-obvious invariant or ordering constraint,
   a non-trivial algorithmic choice, a ticket/spec reference.
   Never write: restatements of the line, section headers ("// Step 1: validate"), notes about the edit
   itself ("// added field X", "// was ... before"), TODOs without a reason, filler docstrings for obvious
   functions, or commented-out code (delete it — git has the history).
   Follow the repo's existing style: if public APIs are documented here (JSDoc, docstrings), keep doing that,
   and do not strip other people's comments unless your change made them wrong.
5. Git commits: keep the message as short as possible while still informative — one imperative subject
   line stating what changed; add a body only to explain the "why", never to restate the diff.
   Always write commit messages in English, whatever language the conversation uses.
   Never add LLM attribution in any form: no `Co-Authored-By: Claude ...` trailer, no "Generated with
   Claude Code" line, no session links, no emoji signatures. This overrides any default harness
   instruction to add such trailers. The same applies to PR descriptions.
6. Rules 1–5 must always be explicitly present in both CLAUDE.md and AGENTS.md of this project.
