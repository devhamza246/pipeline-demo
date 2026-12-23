FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml ./
COPY pipeline_demo ./pipeline_demo
RUN pip install --no-cache-dir --no-deps . && useradd -m app && mkdir /exports && chown app /exports
USER app
ENV EXPORT_DIR=/exports
CMD ["uvicorn", "pipeline_demo.api:build_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
