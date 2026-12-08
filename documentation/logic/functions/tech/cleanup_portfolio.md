# cleanup_portfolio

### Input

- `instrument_id` - id компании

### Output

- 200 OK
- 400 Bad request

### Logic

- Функция проверяет наличие параметра `instrument_id` - в случае отсутствия возвращает ошибку 400 Bad request
- Функция очищает запись по `instrument_id` в Portfolio_positions. В случае отсутствия записи с таким `instrument_id`, функция возвращает 200 OK
