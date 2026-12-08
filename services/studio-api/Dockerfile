FROM python:3.12-slim
WORKDIR /srv
COPY services/studio-api/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY packages/studio_core /pkgs/studio_core
RUN pip install --no-cache-dir /pkgs/studio_core
COPY services/studio-api/app ./app
COPY services/studio-api/migrations ./migrations
ENV STUDIO_DATA_DIR=/data CONTEXT_DIR=/context INTAKE_DIR=/intake FRONTEND_DIR=/nonexistent
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import httpx; httpx.get('http://localhost:8000/api/health').raise_for_status()"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
