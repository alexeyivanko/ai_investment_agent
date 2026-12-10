# sell_position

### Input

- `instrument_id` - id компании
- `shares` (не обязательный)  - кол-во акций
- `price_per_share` (не обязательный) - средняя цена акции в валюте сделки
- `full_price` (не обязательный) - общая стоимость сделки
- `executed_at` (не обязательный) - дата и время исполнения
- `currency` - валюта сделки
- `exchange_rate` (не обязательный) - курс обмена к USD

### Output

- 200 OK
- 400 Bad request
- 422 Unprocessable Content

### Logic

- Проверяется наличие значений всех обязательных параметров.
    - В случае отсутствия хоты бы одного значения, функция возвращает ошибку 400 Bad request
    - В случае наличия всех параметров функция продолжает работу
- Проверяется значение `shares` - в случае наличия значение, оно должно быть больше 0. В ином случае возвращается ошибка 422 Unprocessable Content
- Проверяется значение `full_price` - в случае наличия значение, оно должно быть больше 0. В ином случае возвращается ошибка 422 Unprocessable Content
- Проверяется значение `price_per_share` - в случае наличия значение, оно должно быть больше 0. В ином случае возвращается ошибка 422 Unprocessable Content
- Если значение currency отлично от ‘USD’, проверяется наличие значения в параметре exchange_rate
    - Если значение `exchange_rate` имеется, функция продолжает работу
    - Если значение `exchange_rate` отсутствует, функция возвращает ошибку 400 Bad request
- Проверяется значение параметров `shares`, `price_per_share` и `full_price`.
    - Если имеется меньше 2 из 3 параметров, функция возвращает ошибку 400 Bad request
    - Если отсутствует `shares`, то он рассчитывается по формуле:
    `shares` = `full_price` / `price_per_share`
    - Если отсутствует `full_price`, то он рассчитывается по формуле:
    `full_price` = `shares` * `price_per_share`
    - Если отсутствует `price_per_share`, то он рассчитывается по формуле:
    `price_per_share` = `full_price` / `shares`
    - Если переданы все 3 параметра, функция продолжает работу
- Проверяется значение параметра currency.
    - Если значение ‘USD’:
        - Переменной `calc_avg_cost_usd` присваивается значение `price_per_share`
        - Переменной `calc_full_price_usd` присваивается значение `full_price`
    - В случае наличия значения параметра `currency` отличного от USD, производится расчет стоимости позиции и средней цены акции в USD по формулам:
    `calc_full_price_usd` = `full_price` / `exchange_rate`,
    `calc_avg_cost_usd` = `price_per_share` / `exchange_rate`,
    где:
        - `full_price` - значение входного или рассчитанного параметра `full_price`
        - `price_per_share` - значение входного или рассчитанного параметра `price_per_share`
        - `exchange_rate` - значение входного параметра `exchange_rate`
- Производится вызов функции get_portfolio_positions по `instrument_id`
    - Рассчитывается переменная new_shares по формуле:
    `new_shares` = `old_shares` - `sold_shares`,
    где:
        - `old_shares` - значение атрибута `shares` из таблицы Portfolio_positions
        - `sold_shares` - значение входного параметра `shares` функции sell_position
    - Рассчитывается переменная `pnl_usd` по формуле:
    `pnl_usd` = `calc_full_price_usd` - `old_avg_cost_usd` * `sold_shares`,
    где:
        - `calc_full_price_usd` - рассчитанная переменная полной цены сделки в USD
        - `sold_shares` - значение входного параметра `shares` функции sell_position
        - `old_avg_cost_usd` - значение атрибута `avg_cost_usd` из таблицы portfolio_positions
    - Выполняется доп проверка атрибута `shares` - если его значение меньше чем продаваемые акции (параметр shares) возвращается ошибка 422 Unprocessable Content
- Производится вызов функции add_operation с передачей параметров:
    - `instrument_id` - значение входного параметра `instrument_id`
    - `operation_type_id` = 2
    - `shares` - значение входного или рассчитанного параметра shares
    - `executed_at` - значение входного параметра `executed_at` или текущая дата и время
    - `price_per_share` - значение входного или рассчитанного параметра `price_per_share`
    - `cash_amount` - значение входного или рассчитанного параметра `full_price`
    - `currency` - значение входного параметра `currency`
    - `exchange_rate` - значение входного параметра `exchange_rate` при его наличии
- Производится вызов функции apply_cash_change с параметрами:
    - `currency` - значение входного параметра currency
    - `amount` - значение входного параметра `full_price` с положительным знаком
- Производится вызов функции update_portfolio_position с параметрами:
    - `instrument_id` - значение входного параметра `instrument_id`
    - `shares` - значение рассчитанной переменной `new_shares`
    - `realized_pnl_usd` - значение рассчитанной переменной `pnl_usd`
    - `avg_cost_usd` - только в случае полной продажи позиции (`new_shares` = 0) данное значение так же передается равным 0.
    - `operation_type_id` = 2

Все функции вызываются в рамках одной транзакции к БД. В случае ошибки сохранения в одну из таблиц все изменения откатываются.
