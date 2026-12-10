# split_position

### Input

- `instrument_id` - id компании
- `split_numerator` - числитель сплита акций
- `split_denominator` - делитель сплита акций
- `executed_at` (не обязательный) - дата и время сплита

### Output

- 200 OK
- 400 Bad request
- 404 Not Found

### Logic

- Функция проверяет наличие обязательных атрибутов и в случае отсутствия возвращает ошибку 400 Bad request
- Функция проверяет параметры (в случае не выполнения условия возвращает 400 Bad request):
    - `split_numerator` > 0
    - `split_denominator` > 0
- Производится вызов функции get_portfolio_positions по `instrument_id`
    - В случае отсутствия позиции возвращается ошибка 404 Not Found
    - Рассчитывается переменная `splited_shares` по формуле:
    `splited_shares` = `existed_shares` * `split_numerator` / `split_denominator`,
    где:
        - `existed_shares` - значение атрибута `shares` в ответе функции get_portfolio_positions
        - `split_numerator` - значение входного параметра `split_numerator` функции split_position
        - `split_denominator` - значение входного параметра `split_denominator` функции split_position
    - Рассчитывается переменная `new_avg_cost_usd` по формуле:
    `new_avg_cost_usd` = `old_avg_cost_usd` / (`split_numerator` / `split_denominator`),
    где:
        - `old_avg_cost_usd` - значение атрибута `avg_cost_usd` в ответе функции get_portfolio_positions
        - `split_numerator` - значение входного параметра `split_numerator` функции split_position
        - `split_denominator` - значение входного параметра `split_denominator` функции split_position
- Производится вызов функции add_operation с передачей параметров
    - `instrument_id` - значение входного параметра `instrument_id` этой функции
    - `operation_type_id` = 4
    - `executed_at` - значение входного параметра `executed_at` или текущая дата и время
    - `split_numerator` - значение входного параметра `split_numerator`
    - `split_denominator` - значение входного параметра `split_denominator`
- Производится вызов функции update_portfolio_position с передачей параметров:
    - `instrument_id` - значение входного параметра `instrument_id` этой функции
    - `shares` - значение переменной `splited_shares`
    - `avg_cost_usd` - значение переменной `new_avg_cost_usd`
    - `operation_type_id` = 4

Все функции вызываются в рамках одной транзакции. В случае ошибки все изменения откатываются.