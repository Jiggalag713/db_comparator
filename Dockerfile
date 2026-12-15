FROM python:3.12-slim

ENV TZ=Europe/Moscow \
    DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends make git default-mysql-client && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir "poetry>=2.0,<3" && \
    poetry --version

WORKDIR /db_comparator

COPY pyproject.toml poetry.lock ./

RUN poetry install --no-root

COPY . /db_comparator/

RUN poetry install --no-root

CMD ["poetry", "run", "python3", "headless.py", "--config", "./resources/properties/integration_tests"]
