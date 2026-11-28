# argmax-tender-watch: the Maritime watcher agent. Builds ONLY watcher/ (see .dockerignore); no secrets.
FROM python:3.12-slim
# Maritime docs: slim images need ca-certificates for outbound HTTPS (the TED API).
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY watcher/app.py watcher/rules_bundle.json watcher/inhouse_forward.csv /app/watcher/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
EXPOSE 8080
# Exec form, a real program that reads $PORT (Maritime injects it; never set it here).
CMD ["python", "-u", "/app/watcher/app.py"]
