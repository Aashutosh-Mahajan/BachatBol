FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
COPY api/ api/
COPY agents/ agents/
COPY contracts/*.py contracts/sentences.json contracts/
COPY services/ services/
RUN python -m pip install --no-cache-dir . -r api/requirements-voice.txt -r agents/sarvam/requirements.txt -r agents/graph/requirements.txt
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","api.hosting"]
