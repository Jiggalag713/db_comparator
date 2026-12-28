checks: lint mypy test

run-it-tests:
	@status=0; \
	trap 'docker compose down' EXIT; \
	$(MAKE) build-comparator && \
	$(MAKE) run-infra && \
	$(MAKE) prepare-test-data && \
	$(MAKE) run-comparator && \
	$(MAKE) verify-results && \
	$(MAKE) prepare-test-data-postgres && \
	$(MAKE) run-comparator-postgres && \
	$(MAKE) verify-results-postgres && \
	$(MAKE) run-comparator-postgres-schema && \
	$(MAKE) verify-results-postgres-schema || status=$$?; \
	exit $$status

build-comparator:
	docker compose build comparator

verify-results:
	poetry run python tests/integration/verify_results.py --expected tests/resources/expected/integration_tests_summary.json --results-dir it-results

prepare-test-data: cleanup-test-data create-test-data

run-comparator:
	mkdir -p it-results && chmod 0777 it-results && docker compose run --rm comparator

lint:
	poetry run pylint $$(git ls-files '*.py')

mypy:
	poetry run mypy $$(git ls-files '*.py') --check-untyped-defs --explicit-package-bases

test:
	poetry run python -m pytest tests/unit -vv

test-ui:
	poetry run python -m pytest tests/ui -vv -rs

complexity:
	poetry run xenon --max-absolute C --max-modules B --max-average B $$(git ls-files '*.py')
	poetry run complexipy $$(git ls-files '*.py') --max-complexity-allowed 25 --color no

create-test-data:
	docker compose exec -T mysql mysql -uroot -ptest1 < ./tests/resources/sql/fullfill_sql_data.sql

cleanup-test-data:
	docker compose exec -T mysql mysql -uroot -ptest1 < ./tests/resources/sql/cleanup_test_data.sql

run-infra:
	docker compose down --remove-orphans || true
	docker compose up -d --wait --wait-timeout 120 mysql postgres

tear-down:
	docker compose down

mysql-local-connect:
	mysql -h localhost -P 33006 --protocol=tcp -u root -ptest1

mysql-show-databases:
	mysql -h localhost -P 33006 --protocol=tcp -u root -ptest1 -e "show databases;"

postgres-local-connect:
	psql -h localhost -p 54306 -U postgres

create-test-data-postgres:
	docker compose exec -T postgres psql -U postgres < ./tests/resources/sql/postgres_fullfill_sql_data.sql

cleanup-test-data-postgres:
	docker compose exec -T postgres psql -U postgres < ./tests/resources/sql/postgres_cleanup_test_data.sql

prepare-test-data-postgres: cleanup-test-data-postgres create-test-data-postgres

run-comparator-postgres:
	mkdir -p it-results && chmod 0777 it-results && docker compose run --rm comparator --config ./resources/properties/integration_tests_postgres

verify-results-postgres:
	poetry run python tests/integration/verify_results.py --expected tests/resources/expected/integration_tests_postgres_summary.json --results-dir it-results

run-comparator-postgres-schema:
	mkdir -p it-results && chmod 0777 it-results && docker compose run --rm comparator --config ./resources/properties/integration_tests_postgres_schema

verify-results-postgres-schema:
	poetry run python tests/integration/verify_results.py --expected tests/resources/expected/integration_tests_postgres_schema_summary.json --results-dir it-results