# Эталонные результаты интеграционного прогона

`integration_tests_summary.json` — ожидаемый итог сравнения для данных из
`tests/resources/sql/fullfill_sql_data.sql` при конфиге `resources/properties/integration_tests`
(базы `prod`/`test` на `mysql:3306`, `check_schema: true`).

Формат: по каждой таблице — число различающихся строк (`schema_diff_rows` — расхождения
метаданных из `information_schema.columns`, `data_diff_rows` — расхождения данных,
симметричная разница без учёта порядка строк).

## Как выведены значения (для ручной валидации)

| Таблица | schema_diff_rows | Почему | data_diff_rows | Почему |
|---|---|---|---|---|
| `different_columns` | 1 | в `prod` есть `column3`, в `test` её нет → в diff попадает только строка `column3` из prod (метаданные column1/column2 идентичны) | 0 | данных в таблицах нет |
| `different_column_names` | 2 | `column2` (prod) и `column_two` (test) — обе строки метаданных различаются | 0 | данных нет; набор колонок различается, но таблицы пустые |
| `different_types` | 2 | `column1`: `varchar(10)` vs `int` — строки метаданных с обеих сторон различаются (DATA_TYPE, COLUMN_TYPE, CHARACTER_*) | 0 | данных нет |
| `one_addition_record` | 0 | схемы идентичны | 1 | в prod 3 записи, в test 2 → лишняя запись `(3, 'third_record')` |
| `one_differ_record` | 0 | схемы идентичны | 2 | запись `(2, 'second_record')` vs `(2, 'not_second_record')` — по одной строке с каждой стороны |

## Верификация

После прогона `make run-it-tests` шаг `verify-results` находит свежий
`summary.json` в `it-results/<timestamp>/` и сверяет его с этим файлом
(`tests/integration/verify_results.py`). Любое расхождение — ненулевой exit code, тест красный.

При изменении SQL-фикстур или конфига этот файл нужно обновить и провалидировать вручную.
