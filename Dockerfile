FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH=/app/.venv/bin:$PATH

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

# Exactly the versions in uv.lock. uv itself is not kept in the image.
RUN pip install --quiet uv \
    && uv sync --locked --no-dev --no-editable --no-cache \
    && pip uninstall --quiet --yes uv

COPY configs ./configs
COPY datasets ./datasets
COPY scripts ./scripts

# Deterministic benchmark works with zero configuration and no API keys.
RUN sentinel dataset validate datasets/golden/v1.json

RUN useradd --create-home --uid 1000 sentinel \
    && mkdir -p experiments/results reports \
    && chown -R sentinel experiments reports
USER sentinel

EXPOSE 8000

ENTRYPOINT ["sentinel"]
CMD ["--help"]
