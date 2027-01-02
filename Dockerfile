FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Create a non-root user for running the Shiny server.
RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

# Install third-party dependencies in a separate layer for better build caching.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Copy project source and install the local package.
COPY README.md app.py ./
COPY src ./src
RUN uv sync --frozen --no-dev && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)"]

CMD ["shiny", "run", "--host", "0.0.0.0", "--port", "8000", "app.py"]
