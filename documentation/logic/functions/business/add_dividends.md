# add_dividends

### Input

- `instrument_id` - id компании (можно получить функцией get_instruments)
- `dividends_amount` - сумма начисленных дивидендов
- `currency` - валюта начисления
- `executed_at` (не обязательный) - дата начисления
- `exchange_rate` (не обязательный) - курс обмена к USD

### Output

- 200 OK - Возвращается запись созданная функцией
- 404 Not found
- 400 Bad request

### Logic

- Функция проверяет наличие обязательных параметров и в случае отсутствия возвращает ошибку 400 Bad request
- Функция проверяет значение параметра currency и в случае значения отличного от ‘USD’, проверяет наличие значения в параметре `exchange_rate`
    - В случае отсутствия значения `exchange_rate` функция возвращает ошибку 400 Bad request
    - При наличии значения `exchange_rate` производится расчет переменной `dividends_amount_usd` по формуле:
    `dividends_amount_usd` = `dividends_amount` / `exchange_rate`,
    где:
        - `dividends_amount` - значение входного параметра `dividends_amount` этой функции
        - `exchange_rate` - значение входного параметра `exchange_rate` этой функции
- Вызывается функция add_operation и передаются параметры:
    - `instrument_id` - id компании, полученного в параметре `instrument_id`
    - `operation_type_id` = 3
    - `executed_at` = дата из параметра `executed_at` или sysdate в случае отсутствия
    - `cash_amount` = сумма из параметра `dividends_amount`
    - `currency` = буквенный код валюты из параметра `currency`
    - `exchange_rate` = значение из параметра `exchange_rate` при наличии
- Вызывается функция apply_cash_change и передаются параметры:
    - `currency` - значение входного параметра `currency` этой функции
    - `amount` - значение входного параметра `dividends_amount` этой функции
- Вызывается функция update_portfolio_position и передаются параметры:
    - `instrument_id` - значение входного параметра `instrument_id` этой функции
    - `dividends_usd` - значение переменной `dividends_amount_usd`
    - `operation_type_id` = 3

Все функции вызываются в рамках одной транзакции. В случае ошибки все изменения откатываются.