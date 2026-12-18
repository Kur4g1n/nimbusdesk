# NimbusDesk на ВМ в Яндекс Облаке

[Workflow](../.github/workflows/deploy-vm.yml) предназначен для Kur4g1n/nimbusdesk. Только ручной запуск workflow_dispatch из main. GitHub выделяет временный Ubuntu runner. На ВМ нужны Python 3, Bash, tar, Docker Engine с Compose v2 и доступ пользователя SSH к Docker. Устанавливать runner на ВМ не требуется. Runner подключается по SSH. Требуются sudo без пароля для Docker и открытые 80/443. Caddy получает сертификат, перенаправляет HTTP на HTTPS и проксирует POST /session, /chat, /traces. Прямой порт API привязан к 127.0.0.1. В браузере введите персональный Bearer-токен без префикса в поле «Пароль». После обновления страницы авторизация сбрасывается.

## Доверие к ВМ

До запуска в доверенной консоли самой ВМ получите **публичный** ключ хоста:

```sh
cut -d ' ' -f 1,2 /etc/ssh/ssh_host_ed25519_key.pub
```

В Settings → Environments → nimbus-vm → Environment variables добавьте NIMBUS_HOST_KEY со строкой `ssh-ed25519 AAAA…` целиком, без комментария. Это ключ сервера, он отличается от пользовательского ключа авторизации. При его отсутствии workflow остановится до подключения. Если ВМ заменена, заново проверьте ключ через доверенную консоль. Для входа нужен пользовательский приватный ключ, пригодный для неинтерактивной аутентификации.

Окружение ограничено веткой main. Защитите ветку от непроверенных изменений. Проверяйте изменения workflow, Python-кода, Dockerfile и скриптов перед запуском. Все они имеют доступ к данным стенда. Не включайте shell tracing и не выводите docker inspect, env или раскрытую конфигурацию Compose. Доступ к Docker эквивалентен доступу к секретам контейнеров.

## GitHub Environment nimbus-vm

| Variables | Назначение |
|---|---|
| NIMBUS_VM_IP | Публичный IPv4 ВМ, приоритетный адрес SSH. Для подключения через DNS удалите переменную |
| NIMBUS_HOSTNAME | nimbusdesk.aekargopolov-hse.ru, резервный адрес SSH и метка приложения |
| NIMBUS_HOST_KEY | Проверенный публичный ключ хоста, требуется до запуска |
| NIMBUS_SSH_PORT | 22 |
| NIMBUS_DEPLOY_DIR | nimbusdesk, имя каталога в домашней директории пользователя |
| NIMBUS_PORT | 18763, локальный порт приложения на ВМ |
| NIMBUS_CONFIG | baseline либо candidate |
| NIMBUS_INDEX_MODE | sync для расчёта на runner, import для готового файла на ВМ |
| NIMBUS_INDEX_FILE | /var/lib/nimbusdesk/index/knowledge.ragidx, только import |
| NIMBUS_INDEX_SHA256 | SHA-256 от доверенного сборщика, только import |

**Environment secrets** — NIMBUS_SSH_USER, NIMBUS_SSH_KEY, NIMBUS_DB_PASSWORD, NIMBUS_ALICE, NIMBUS_ANTON, NIMBUS_BORIS, NIMBUS_OLGA, LLM_API_KEY. Используется исходное содержимое без Base64. Для существующего тома пароль должен совпадать с паролем БД. Изменение переменной не меняет пароль внутри PostgreSQL. Секреты передаются по SSH в stdin процесса. Файл .env на сервер не копируется.

## Модель

| Variables | Назначение |
|---|---|
| LLM_PROVIDER | openai для RouterAI и других совместимых API |
| LLM_BASE_URL | HTTPS-префикс, сейчас https://routerai.ru/api/v1. Для OpenAI задайте https://api.openai.com/v1 |
| LLM_PATH | Необязательный относительный путь вместо chat/completions или responses |
| LLM_MODEL | openai/gpt-6-luna для RouterAI |
| LLM_API | chat или responses |
| LLM_STREAM | true для SSE или false для одного JSON-ответа |
| LLM_AUTH | bearer, api-key либо none |
| LLM_MAX_TOKENS | 800, лимит ответа на попытку |
| LLM_TOKEN_FIELD | max_tokens, max_completion_tokens или max_output_tokens |
| LLM_EXTRA_JSON | Необязательный JSON-объект без секретов, например `{"temperature":0,"stream_options":{"include_usage":true}}` для совместимых Chat Completions |
| CURRENCY_RATE | Число единиц расчётной валюты за 1 USD. Для USD укажите 1. Стоимость в USD равна usage.cost / CURRENCY_RATE. Курс задаётся вручную и применяется после повторного деплоя |
| ALLOW_PAID | disabled. Значение approved разрешает внешние вызовы только после согласования бюджета |

Для смены API проверьте адрес и замените LLM_API_KEY ключом именно этого провайдера. Не отправляйте ключ RouterAI на другой домен. Для режима openai задавайте LLM_BASE_URL явно. Поддерживается текстовая генерация, без универсальной совместимости с нестандартными расширениями. В деплое health.py проверяет конфигурацию без генерации. make health при разрешённой оплате также проверяет план модели. Лимит расходов установите у провайдера. Текущий учебный стенд не прошёл проверку качества для боевого использования.

## Индекс и будущий запуск

В режиме sync [скрипт runner](../deploy/runner.sh) получает по SSH кэш предыдущего успешного запуска из ~/nimbusdesk/cache.json. [Сборщик](../deploy/runner_index.py) использует SHA-256 версии кодировщика и содержимого с заголовком. При неизменном корпусе векторы полностью переиспользуются. При изменении прав переиспользуются веса, метаданные заново берутся из корпуса приложения. Удалённые записи не переносятся. Изменяя алгоритм, обновите ENCODER в embedding.py. Первый запуск без кэша рассчитает всё. Кэш и индекс содержат слова закрытых документов. Они не публикуются в GitHub Cache, artifacts или Git.

Для режима import создайте файл локально через `make index-build` или экспортируйте из БД через `make index-export` на актуальном стенде. По умолчанию используется .private/knowledge.ragidx. Передайте файл приватным способом на ВМ, права 0600, каталог 0700. Обновите NIMBUS_INDEX_FILE и NIMBUS_INDEX_SHA256. Локальная проверка — `make index-verify INDEX_SHA256=...`. Импорт — `make index-import INDEX_SHA256=...`.

После публикации проверенного кода в приватный репозиторий ручной запуск доступен в Actions → NimbusDesk → Run workflow → main. По умолчанию запускаются только проверки. Включите deploy для развёртывания после проверок. Образ собирается на ВМ. Импорт проверяет SHA-256, формат, корпус, набор фрагментов и векторы. Транзакция заменяет только docs. Compose-проект nimbus3 сохраняет том БД. Завершение проверяется через health.py. При неудаче после импорта автоматического отката всего стека нет. Верните проверенную версию в main и повторите с совместимым индексом. Каталоги старых выпусков в releases сохраняются, контролируйте место на диске.
