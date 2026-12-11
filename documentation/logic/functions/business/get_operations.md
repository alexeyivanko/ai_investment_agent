# get_operations

### Input

- `instrument_id` (не обязательный)
- `operation_type_id` (не обязательный)
- `created_after` (не обязательный)
- `created_before` (не обязательный)
- `executed_after` (не обязательный)
- `executed_before` (не обязательный)
- `shares` (не обязательный)
- `price_per_share` (не обязательный)
- `cash_over` (не обязательный)
- `cash_below` (не обязательный)
- `currency` (не обязательный)
- `include_canceled` (не обязательный) - по умолчанию FALSE

### Output

- 200 OK - лист операций с всеми атрибутами таблицы Operations

### Logic

- В случае наличия значения TRUE в параметре `include_canceled`, запрос выбирает все записи (атрибут canceled не указывается в SQL запросе)
- Функция формирует динамический SQL запрос к таблице Operations на основании предоставленных параметров вида (ниже пример запроса для всех необязательных переданных параметров):

```sql
SELECT *
FROM operations
WHERE canceled = FALSE 
			AND (instrument_id IS NULL OR instrument_id = :instrument_id)
			AND (operation_type_id IS NULL OR operation_type_id = :operation_type_id)
			AND (:created_after IS NULL OR created_at >= :created_after)
			AND (:created_before IS NULL OR created_at <= :created_before)
			AND (:executed_after IS NULL OR executed_at >= :executed_after)
			AND (:executed_before IS NULL OR executed_at <= :executed_before)
			AND (shares IS NULL OR shares = :shares)
			AND (price_per_share IS NULL OR price_per_share = :price_per_share)
			AND (:cash_over IS NULL OR cash_amount >= :cash_over)
			AND (:cash_below IS NULL OR cash_amount <= :cash_below)
			AND (:currency IS NULL OR currency = :currency)
ORDER BY executed_at ASC, created_at ASC, id ASC;
```

- Функция возвращает лист полученных операций в ответе
