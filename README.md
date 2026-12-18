# NimbusDesk

[Открыть чат](https://nimbusdesk.aekargopolov-hse.ru/) · [Отчёт по ДЗ 3](reports/REPORT.md) · [Видео · 2 мин 24 с](https://drive.google.com/file/d/1Sj86FXyrceSUMTl_kujwKsqYAv-pN8Vw/view) · [Сценарий](docs/DEMO.md) · [Замеры и трассы](reports/)

Введите выданный токен в поле «Пароль». Спросите «Пройдёт ли файл 1500 МиБ на нашем тарифе?». Помощник проверит тариф, найдёт инструкцию и покажет источники. Напишите «Запомни, мой проект называется Север». В новом диалоге спросите «Как называется мой проект?».

## Как повторить проверку

В корне клона нужны Docker с Compose и Make. Первый запуск создаст локальный `.env`.

```sh
make up && make seed && make health
make test       # все проверки без ключа модели
make faults     # только управляемые сбои
make summary    # пересчёт сохранённых результатов
make gate       # тесты и решение о выпуске
```

Для проверки сбоя в браузере без ключа выполните `make demo-up` и откройте [локальный чат](http://127.0.0.1:8080). [Остановка и восстановление сервиса](docs/DEMO.md#сбои-в-браузере).

Для чата с настоящей моделью и новых замеров [настройте модель](docs/DEVELOPMENT.md#внешняя-генерация). С разрешённой оплатой следующие команды расходуют квоту и перезаписывают одноимённые замеры.

```sh
make up && make health
make dev
make eval CONFIG=baseline
make eval CONFIG=candidate
make personal CONFIG=candidate
make judge
for n in 1 4 8; do make load CONFIG=candidate CONCURRENCY=$n; done
make rollback
```

Для разработки выполните `make install`, затем `make check`. Перед повторным подсчётом [проверьте новые ответы](docs/DEVELOPMENT.md#эксперименты). `make web-dev` запускает локальный стенд на http://127.0.0.1:8080. `make down` сохраняет данные. **`make clean` удаляет том PostgreSQL проекта со всеми диалогами и обращениями.**

[Разработка и CLI](docs/DEVELOPMENT.md) · [Деплой](docs/DEPLOY.md) · [Условие](https://github.com/KissOfTheVoid/mlops-hw-3-base/blob/bc7cb1af0922c35d6da45e389a0636fc8edb159053c933e06f5449040495b0a2/ASSIGNMENT.md)
