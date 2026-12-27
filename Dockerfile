FROM python:3.12-slim

ENV TZ=Europe/Moscow \
    DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends make git default-mysql-client && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /db_comparator

COPY requirements.txt ./

# requirements.txt is generated from poetry.lock and contains exact pins
# with hashes; --only-binary forbids building source distributions,
# which could run setup scripts; --require-hashes enforces integrity
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt

COPY . /db_comparator/

RUN useradd --create-home appuser && \
    mkdir -p /comparator/test_results && \
    chown -R appuser:appuser /db_comparator /comparator

USER appuser

# Headless CLI as the image entrypoint (issue #112): `docker run image
# --config /db_comparator/config.json` just works, extra args override
# the CMD. The compose services keep the default config arguments.
ENTRYPOINT ["python3", "headless.py"]
CMD ["--config", "./resources/properties/integration_tests"]
