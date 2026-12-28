FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[anthropic,openai,otlp,pgvector]"

COPY config ./config
COPY prompts ./prompts
COPY knowledge ./knowledge
COPY evals ./evals

RUN useradd --create-home agente && mkdir .dados && chown agente:agente .dados
USER agente

ENTRYPOINT ["agente"]
CMD ["conversar"]
