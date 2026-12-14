checks: lint mypy test

run-it-tests: build-comparator run-infra prepare-test-data run-comparator verify-results tear-down

build-comparator:
	docker compose build comparator

verify-results:
	poetry run python3 tests/integration/verify_results.py --expected tests/resources/expected/integration_tests_summary.json --results-dir it-results

prepare-test-data: cleanup-test-data create-test-data

run-comparator:
	docker compose run --rm comparator

lint:
	poetry run pylint $$(git ls-files '*.py')

mypy:
	poetry run mypy $$(git ls-files '*.py') --check-untyped-defs --explicit-package-bases

test:
	poetry run python3 -m pytest -vv

complexity:
	poetry run xenon --max-absolute C --max-modules B --max-average B headless.py main_file.py configuration helpers logic ui_logic ui_elements custom_ui_elements
	poetry run complexipy headless.py main_file.py configuration helpers logic ui_logic ui_elements custom_ui_elements --max-complexity-allowed 25 --color no

create-test-data:
	docker compose exec -T mysql mysql -uroot -ptest1 < ./tests/resources/sql/fullfill_sql_data.sql

cleanup-test-data:
	docker compose exec -T mysql mysql -uroot -ptest1 < ./tests/resources/sql/cleanup_test_data.sql

run-infra:
	docker compose up -d --wait --wait-timeout 120 mysql

tear-down:
	docker compose down

mysql-local-connect:
	mysql -h localhost -P 33006 --protocol=tcp -u root -ptest1

mysql-show-databases:
	mysql -h localhost -P 33006 --protocol=tcp -u root -ptest1 -e "show databases;"