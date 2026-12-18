# Разработка

После `make up && make seed` запустите `make web-dev` и откройте http://127.0.0.1:8080. Caddy читает HTML, CSS и JavaScript с диска. Обновите вкладку после правок. Пароль локального пользователя — значение ALICE из .env.

Для разработки нужны uv и Node.js. `make install` синхронизирует Python 3.12 из uv.lock и проверяет JavaScript. Веб-клиент без пакетных зависимостей. `make web-check` проверяет синтаксис JS, `make lint` также проверяет Python, `make format` форматирует Python.

Для удалённого CLI нужны Python 3.11+, client.py и transport.py. Задайте NIMBUS_TOKEN в окружении, затем выполните

```sh
export NIMBUS_URL=https://nimbusdesk.aekargopolov-hse.ru
python3 client.py alice demo message 'Какой у нас тариф?'
python3 client.py alice demo traces
```

Пользователя определяет токен. В контейнере без NIMBUS_TOKEN клиент берёт одноимённую переменную тестового пользователя.

## GitHub Actions

В Kur4g1n/nimbusdesk откройте Actions → NimbusDesk → Run workflow на main. По умолчанию выполняются только проверки на временном GitHub-hosted runner без доступа к секретам ВМ. Для развёртывания отдельно включите deploy. После успешной проверки задание deploy читает переменные и секреты из окружения nimbus-vm. Публикация коммита не запускает деплой.

Файл `.env` нужен только при локальном запуске из каталога с Makefile и compose.yaml. Git и Docker исключают его. ВМ получает параметры по SSH от runner. Локальные файлы с учётными данными и индексом для Actions не нужны.

## Запуск из клона

Нужны Docker с Compose, Make и Python 3.11+ на хосте. Поддерживаются docker-compose и docker compose. Проверено с Colima на ARM64, 4 vCPU, 8 ГиБ RAM, без GPU. Если используется установленная Colima, сначала выполните `colima start`. При первом запуске скачиваются образы Docker. На хосте нет Python-зависимостей проекта.

```sh
make up
make seed
make health
make test
docker-compose exec -T app python client.py alice demo traces
```

Если доступен только плагин Compose, в примерах CLI пишите `docker compose`. Make сам выбирает вариант. Первый запуск создаёт локальный .env с правами 600 и случайными DB_PASSWORD, ALICE, ANTON, BORIS, OLGA. Храните его до удаления тома PostgreSQL. Порт приложения привязан к 127.0.0.1:18763. Прочие сервисы доступны внутри Compose. При изменении исходников повторите make up. Команда make seed атомарно пересобирает документы и векторы памяти, сохраняет факты, диалоги и обращения. Начальные справочники и тикеты читает domain из файла в образе. При изменении данных нужна также пересборка.

- `make down` останавливает стенд и оставляет данные.
- `make clean` удаляет контейнеры и тома nimbus3, включая PostgreSQL со всеми обращениями. Файлы reports и .env остаются.
- `make switch CONFIG=candidate` меняет конфигурацию запущенного приложения. Для возврата выполните `make switch CONFIG=baseline`. Не переключайте приложение во время оценки, поскольку bench работает через exec.
- `make rollback` демонстрирует переход туда и обратно с проверкой трёх реплик одного диалога. Требуется модель. Приложение перезапускается в изолированном пространстве.

## API и трассы

POST /chat принимает Authorization Bearer с токеном из окружения и JSON с обязательными session, idempotency_key, operation. Пример тела:

```json
{"session":"s1","idempotency_key":"example-1","operation":"message","text":"Покажи T100"}
```

Операции message требуют text, remember и update_memory принимают memory_key и value, delete_memory принимает memory_key, confirm_proposal принимает proposal из предыдущего end. В браузере есть форма «Память между диалогами» для ОС. Повторное сохранение меняет версию того же факта. Через API и CLI можно задавать произвольные ключи. Текстовое «да» ничего не создаёт. При повторе ключа владельца с тем же телом возвращается JSON предыдущего результата и replay=true. Изменённое тело или параллельный запрос в занятый диалог дают 409. Переполнение пула даёт 429.

SSE start содержит ID, tool сообщает о начале и результате инструмента, model о начале генерации, proposal передаёт черновик, text передаёт строку, end содержит итоговую трассу с состоянием done или error. При отмене см. POST /traces с пустым объектом. Для просмотра используйте `docker-compose exec -T app python client.py alice s traces`, добавьте ID для подробностей. Доступны последние 50 собственных запросов. Снимки рассчитаны только на учебные данные, не вводите секреты в чат. Полная запись запроса хранится в PostgreSQL. Для доступа из облачного CLI достаточно токена одного пользователя.

## Эксперименты

```sh
make verify
make dev
make eval CONFIG=baseline
make eval CONFIG=candidate
for n in 1 4 8; do make load CONFIG=candidate CONCURRENCY=$n; done
python3 tools/show.py reports/*-eval.jsonl
make summary
make gate
```

Команды оценки и нагрузки **перезаписывают** соответствующие JSONL в reports. Сохраните копию при необходимости. Каждый запуск создаёт отдельные тестовые пространства в PostgreSQL. Bench запускает тот же HTTP-обработчик в дочернем процессе с заданной конфигурацией. Для генерации требуется настроенный внешний API. Прогоны расходуют квоту. Перед summary проверьте вручную смысловые оценки в reports/review.tsv по новым ответам. При изменении ответов summary остановится и выведет новый хеш. После проверки обновите соответствующее поле reports/review-hashes.json. Уровень нагрузки должен быть положительным. Вручную сверьте попытки обеих версий, включая сформулированный ответ и ссылки на источники.

## Внешняя генерация

[Полная таблица параметров](DEPLOY.md#модель). Для Docker Compose задайте PROVIDER=openai, LLM_BASE_URL=https://routerai.ru/api/v1, LLM_MODEL=openai/gpt-6-luna, CURRENCY_RATE=83.2852, LLM_MAX_TOKENS=800 и при согласованном бюджете ALLOW_PAID=approved. Передайте LLM_API_KEY через окружение, затем выполните make up. Во время проверки без ключа оставьте ALLOW_PAID=disabled. Каждое новое сообщение требует модели. При ALLOW_PAID=approved команда make health проверяет её реальным запросом. Платные прогоны не входят в make test.

## Материалы

Использованы [база задания](https://github.com/KissOfTheVoid/mlops-hw-3-base) и [лекция Евгения Чернова по Compose](https://github.com/aesedeu/mlops-course/tree/c32c424a4ff86bd42e31e374ab5bc4f829584e57/03_compose_mlops). Из docker-compose.yml и Makefile лекции адаптированы YAML anchors для общего окружения, зависимость от готовности PostgreSQL, постоянные тома и команды управления жизненным циклом. Вместо отдельного стека мониторинга для этого небольшого корпуса используется просмотрщик трасс в CLI.
