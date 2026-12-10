# update_portfolio_position

### Input

- `instrument_id` - id компании
- `operation_type_id` - id типа операции для сверки условий в логике функции
- `shares` (не обязательный) - количество акций
- `avg_cost_usd`  (не обязательный) - средняя цена акции
- `realized_pnl_usd` (не обязательный) - реализованная прибыль в USD
- `dividends_usd` (не обязательный) - дивидендный доход в USD

| Параметр | Поведение |
| --- | --- |
| `shares` | Установить новое значение |
| `avg_cost_usd` | Установить новое значение |
| `realized_pnl_usd` | Прибавить к существующему |
| `dividends_usd` | Прибавить к существующему |

### Output

- 200 OK
- 409 Conflict

### Logic

- Функция проверяет наличие записи с указанным в параметре `instrument_id` в таблице Portfolio_positions.
    - Если позиция ещё не создана и операция (`operation_type_id`) — SELL, DIVIDENDS или SPLIT, возвращается ошибка 409 Conflict
    - Если позиция ещё не создана и операция (`operation_type_id`) — BUY, запись создается с атрибутами:
        - Значение `shares` - сохраняется в атрибут shares таблицы portfolio_positions
        - Значение `avg_cost_usd` - сохраняется в атрибут `avg_cost_usd` таблицы portfolio_positions
        - `realized_pnl_usd` - присваивается значение 0
        - `dividends_usd` - присваивается значение 0
        - `updated_at` - принимается значение текущей даты и времени
- В случае наличия записи функция производит обновление записи в таблице Portfolio_Positions по `instrument_id`:
    - `shares` - значение параметра shares при наличии
    - `avg_cost_usd` - значение параметра avg_cost_usd при наличии
    - `realized_pnl_usd` - значение входного параметра realized_pnl_usd + текущее значение атрибута realized_pnl_usd таблицы Portfolio_Positions
    - `dividends_usd` - значение входного параметра dividends_usd + текущее значение атрибута dividends_usd таблицы Portfolio_Positions
    - `updated_at` - текущая дата и время

При отсутствии значения параметра, данный атрибут не обновляется в БД.
