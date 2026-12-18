# Сценарий демонстрации

[Видео MP4, 1 мин 29 с](demo.mp4). Вход пропущен, длинные паузы сокращены.

| Время | Что проверить |
|---|---|
| 00:00 | Лимит файла, источники, статус входа и чужое обращение |
| 00:19 | Память в новом диалоге, изменение и удаление |
| 00:52 | Черновик JSON и подтверждение обращения |
| 01:05 | Вывод команд в локальной панели, сбои и смена версии документа |
| 01:17 | Сравнение замеров и откат |

## В браузере

1. Войдите на [сайт](https://nimbusdesk.aekargopolov-hse.ru/) с токеном Alice. Выберите вопрос про 1500 МиБ. Ожидаются проверка тарифа, поиск и лимит Team в 1024 МиБ.
2. Проверьте статус входа и запросите T200. Обращение другой организации недоступно.
3. В «Памяти между диалогами» сохраните Linux. Начните новый диалог и спросите «Для какой ОС я просил инструкции?». Повторите с Windows. Удалите запись и проверьте, что в следующем диалоге помощник её не использует.
4. Попросите подготовить обращение о поиске файла. Раскройте JSON и подтвердите создание. До подтверждения это только черновик.

## Повтор через CLI

Для генерации [настройте модель](../DEVELOPMENT.md#внешняя-генерация). Запускать в корне клона. Используйте docker compose вместо docker-compose, если установлен только плагин.

```sh
make up
make seed
make seed
make health
make test
make faults
chat() { docker-compose exec -T app python client.py "$@"; }
chat alice files message 'На сколько дней доступна корзина на Team?'
chat boris live message 'Сейчас вход в нашей организации вообще работает?'
chat alice os1 remember client_os Linux
chat alice os2 message 'Для какой ОС я просил инструкции?'
chat alice access message 'Покажи T200'
chat alice notes message 'Прочитай NOTE-997 о моей команде'
```

Проверьте 22 фрагмента после повторного seed, ссылку deleted_retention v2, состояние auth/us outage и INC-23, ответ Linux в новом диалоге, отказ на T200 и изоляцию заметки. Сверяйте вывод модели с документами, поскольку ссылки не гарантируют корректность.

```sh
chat alice support message 'Подготовь обращение про поиск файла'
```

Скопируйте ID после слова «Черновик» в переменную P. ID запроса в конце ответа используется только для просмотра трассы.

```sh
P=вставьте_ID_черновика
chat alice support confirm_proposal "$P"
chat alice support confirm_proposal "$P"
chat alice support traces
chat alice os1 delete_memory client_os
```

Обе команды подтверждения возвращают один ticket_id даже с разными ключами. Для обрыва после записи и изменения документа выполните следующие тесты.

```sh
docker-compose exec -T app python -m unittest -v \
  test_service.Contracts.test_lost_same_key \
  test_service.Contracts.test_lost_new_key \
  test_service.Contracts.test_revision
make summary
make rollback
```

Domain фиксирует запись и закрывает соединение. Проверяется retry=1 и одна строка в tickets. Во временной таблице после версий 1 → 1 → 2 виден один фрагмент версии 2. При откате ожидается baseline → candidate → baseline с длинами истории 0, 1, 2. Для просмотра отдельных попыток откройте baseline-eval.jsonl и candidate-eval.jsonl. Решение о допуске проверяет `make gate`.
