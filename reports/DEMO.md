# Сценарий демонстрации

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
