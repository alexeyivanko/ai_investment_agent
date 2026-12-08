# recalc_balances

### Input

нет входных параметров

### Output

- 200 OK

### Logic

- Функция производит очистку таблицы portfolio_cash_balances
- функция производит выборку всех операций движения средств из таблицы Operations SQL запросом:

```sql
SELECT
    currency,
    SUM(
        CASE
            WHEN operation_type_id IN (1, 6)
                THEN -cash_amount
            WHEN operation_type_id IN (2, 3, 5)
                THEN cash_amount
            ELSE 0
        END
    ) AS cash_balance
FROM operations
WHERE canceled = FALSE
  AND currency IS NOT NULL
GROUP BY currency;
```

- Результат выполнения используется для сохранения в таблицу portfolio_cash_balances.

Все действия производятся в рамках одной транзакции.
