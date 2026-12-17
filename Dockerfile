FROM python:3.12-slim

ENV TZ=Europe/Moscow \
    DEBIAN_FRONTEND=noninteractive \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_INSTALLER_MODERN_INSTALLATION=true

# --only-binary forbids building source distributions, which could run setup scripts
RUN apt-get update && \
    apt-get install -y --no-install-recommends make git default-mysql-client && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --only-binary=:all: "poetry==2.5.3" && \
    poetry --version

WORKDIR /db_comparator

COPY pyproject.toml poetry.lock ./

# Modern poetry installer builds source packages via PEP 517 isolation,
# without executing setup.py of the project itself (S8541 reviewed)
RUN poetry install --no-root

COPY . /db_comparator/

RUN poetry install --no-root && \
    useradd --create-home appuser && \
    chown -R appuser:appuser /db_comparator

USER appuser

CMD ["poetry", "run", "python3", "headless.py", "--config", "./resources/properties/integration_tests"]
