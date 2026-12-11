# recalc_portfolio_positions

### Input

- `instrument_id` - id компании

### Output

- 200 OK
- 404 Not found

### Logic

- функция производит очистку таблицы портфеля вызовом функции cleanup_portfolio с передачей параметра:
    - `instrument_id` - значение параметра `instrument_id`
- функция производит выборку всех операций пользователя из таблицы Operations вызовом функции get_operations с передачей параметров:
    - `instrument_id`- id компании
    - `include_canceled` = FALSE
- По полученному списку операций производится последовательный расчет и вызов соответствующих функций:
    - для операций покупки:
        - Производится вызов функции `get_portfolio_positions`.
        - Производится вызов функции `update_portfolio_position` с параметрами:
            - `instrument_id` - значение входного параметра `instrument_id`
            - `shares` - значение рассчитывается аналогично алгоритму описанному в функции buy_position
            - `avg_cost_usd` - значение рассчитывается аналогично алгоритму описанному в функции buy_position
    - для операций продажи:
        - Производится вызов функции `get_portfolio_positions`.
        - Производится вызов функции `update_portfolio_position` с параметрами:
            - `instrument_id` - значение входного параметра `instrument_id`
            - `shares` - значение рассчитывается аналогично алгоритму описанному в функции sell_position
            - `avg_cost_usd` - значение рассчитывается аналогично алгоритму описанному в функции sell_position
            - `realized_pnl_usd` - значение рассчитывается аналогично алгоритму описанному в функции sell_position
    - для операций начисления дивидендов:
        - Вызывается функция `update_portfolio_position` и передаются параметры:
            - `instrument_id` - значение входного параметра `instrument_id` этой функции
            - `dividends_usd` - значение переменной dividends_amount_usd, рассчитывается аналогично алгоритму описанному в функции add_dividends
    - для операций сплита акций:
        - Производится вызов функции `get_portfolio_positions` по `instrument_id`
        - Производится вызов функции `update_portfolio_position` с передачей параметров:
            - `instrument_id` - значение входного параметра `instrument_id` этой функции
            - `shares` - рассчитывается аналогично алгоритму описанному в функции split_position
            - `avg_cost_usd` - рассчитывается аналогично алгоритму описанному в функции split_position

Функция recalc_portfolio_positions использует расчётную логику бизнес-функций, но не вызывает сами buy_position, sell_position, add_dividends или split_position. При пересчёте запрещено вызывать бизнес-функции  buy_position, sell_position, add_dividends или split_position, поскольку они создают новые записи в operations и изменяют денежные балансы.
