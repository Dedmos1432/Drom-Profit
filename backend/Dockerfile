ARG PYTHON_IMAGE=python:3.14.10-slim-bookworm@sha256:e60ad028afdcdd14772a3d46decf0eaf616720f9102aeb4397a2045ff6718c3d
FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv/backend
ARG REQUIREMENTS_FILE=requirements.txt
COPY requirements.txt requirements-production.txt ./
RUN python -m pip --isolated install --no-cache-dir --only-binary=:all: \
        --index-url https://pypi.org/simple -r "$REQUIREMENTS_FILE" \
    && groupadd --gid 10001 backend \
    && useradd --uid 10001 --gid backend --create-home backend
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS production
COPY --from=release_shared override-fields.json parser-core.schema.json /srv/shared/
COPY --from=release_shared fixtures/import-snapshots.json fixtures/demo-aliases.json /srv/shared/fixtures/

FROM runtime AS test
USER root
COPY requirements-dev.txt ./
RUN python -m pip --isolated install --no-cache-dir --only-binary=:all: \
        --index-url https://pypi.org/simple -r requirements-dev.txt
COPY tests ./tests
USER 10001:10001
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
