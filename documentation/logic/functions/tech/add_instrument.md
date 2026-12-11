# add_instrument

### Input

- `ticker`
- `company`
- `invest_idea`
- `target_weight`
- `status`

### Output

- 200 OK - возвращается созданная запись
- 400 Bad request
- 422 Unprocessable Content

### Logic

- Проверяется наличие всех параметров
    - В случае отсутствия хотя бы одного из параметров, возвращается ошибка 400 Bad request
    - В случае наличия всех параметров функция продолжает работу
- Проверяется значение `target_weight`
    - Если значение больше 0 и меньше 100 функция продолжает работу
    - Если значение за пределами диапазона проверки функция возвращает ошибку 422 Unprocessable Content
- Создается или обновляется запись в таблице instruments с атрибутами:
    - `id` - sequence id таблицы,
    - `ticker` - параметр ticker,
    - `company` - параметр company,
    - `invest_idea` - параметр invest_idea,
    - `target_weight` - параметр target_weight,
    - `status` - параметр status
- Созданная запись вместе с `id` записи возвращается в ответе функции.
