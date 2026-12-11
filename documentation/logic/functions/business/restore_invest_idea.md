# restore_invest_idea

### Input

- `instrument_id` - id компании
- `invest_idea` - текстовое описание инвестиционной идеи
- `target_weight` - целевой процент от портфеля

### Output

- 200 OK
- 400 Bad request
- 409 Conflict
- 422 Unprocessable Content

### Logic

- Проверяется наличие всех параметров
    - В случае отсутствия хотя бы одного из параметров, возвращается ошибка 400 Bad request
    - В случае наличия всех параметров функция продолжает работу
- Проверяется значение `target_weight`
    - Если значение входит в диапазон от 0 до 100 функция продолжает работу
    - Если значение за пределами диапазона проверки функция возвращает ошибку 422 Unprocessable Content
- Функцией `get_instruments` проверяется наличие записи в таблице Instruments по атрибуту `ticker`:
    - При наличии записи функция продолжает работу
    - При отсутствии записи возвращается ошибка 404 Not Found
- Вызывается функция `update_instrument` с передачей параметров:
    - `id` - параметр `instrument_id`,
    - `invest_idea` - параметр `invest_idea`,
    - `target_weight` - параметр `target_weight`
    - `status` = ACTIVE
- Возвращается ответ функции add_instrument
