FROM node:22-slim AS web
WORKDIR /build
COPY web/package*.json web/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# Which optional screens to show. Empty hides them.
ARG NEXT_PUBLIC_VOICE_INPUT= NEXT_PUBLIC_VOICE_SETUP= NEXT_PUBLIC_RECEIPTS= NEXT_PUBLIC_STATEMENTS= NEXT_PUBLIC_COACH= NEXT_PUBLIC_OWN_VOICE= NEXT_PUBLIC_CALL_COACH=
ENV NEXT_PUBLIC_API_BASE=/ NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/app/static SARVAM_DAILY_CAP_PAISE=0 FORWARDED_ALLOW_IPS=127.0.0.1
COPY pyproject.toml ./
COPY api/ api/
COPY contracts/*.py contracts/sentences.json contracts/
COPY agents/ agents/
COPY services/ services/
RUN python -m pip install --no-cache-dir . -r api/requirements-voice.txt -r agents/sarvam/requirements.txt -r agents/graph/requirements.txt
COPY --from=web /build/out static/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=4s --retries=12 CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/health',timeout=3)"
CMD ["python","-m","api.hosting"]
