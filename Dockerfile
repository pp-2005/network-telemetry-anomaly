FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
ENV NTAD_ROOT=/app

# Artifacts (trained model + dashboard payload) are produced on the host by
# `python -m ntad.pipeline` and mounted at runtime by docker-compose.yml.
COPY pyproject.toml README.md constraints.txt ./
COPY src ./src
RUN pip install --no-cache-dir -c constraints.txt .

EXPOSE 8000 8501

CMD ["uvicorn", "ntad.api:app", "--host", "0.0.0.0", "--port", "8000"]
