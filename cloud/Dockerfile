# Build context is the repo root; see docker-compose.yml.
# cloud/training.py imports gateway.forecast.*, so the gateway package
# (and its dependencies, hence the shared root requirements.txt) is
# needed here too.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt requirements.txt
COPY cloud/requirements.txt cloud/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -r cloud/requirements.txt

COPY contracts/ contracts/
COPY gateway/ gateway/
COPY eval/__init__.py eval/thermal.py eval/iex_prices.py eval/
COPY eval/data/iex_dam_hourly.csv eval/data/
COPY cloud/ cloud/

ENV PYTHONPATH=/app
# A host such as Render says which port to listen on in $PORT; docker-compose leaves it unset (8030).
CMD ["sh", "-c", "exec uvicorn cloud.api:app --host 0.0.0.0 --port ${PORT:-8030}"]
