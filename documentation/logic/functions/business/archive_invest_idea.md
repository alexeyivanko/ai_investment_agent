# archive_invest_idea

### Input

- `instrument_id`
- `invest_idea`

### Output

- 200 OK
- 400 Bad request

### Logic

- Функция проверяет наличие обязательных параметров.
    - В случае отсутствия значений возвращает ошибку 400 Bad request
    - При наличии параметров функция продолжает работу
- Вызывается функция `update_instrument` с передачей параметров:
    - `id` - значение из входящего параметра `instrument_id` этой функции
    - `invest_idea` - значение входящего параметра `invest_idea` этой функции
    - `target_weight` = 0
    - `status` = ARCHIVED
