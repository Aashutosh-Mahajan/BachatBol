FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
COPY api/ api/
COPY agents/ agents/
COPY contracts/*.py contracts/sentences.json contracts/
# The ledger lives on a separate branch until integration.
RUN --mount=type=bind,source=.,target=/source,ro \
    if [ -d /source/services ]; then cp -R /source/services ./services; fi
RUN python -m pip install --no-cache-dir . -r agents/sarvam/requirements.txt -r agents/graph/requirements.txt
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
