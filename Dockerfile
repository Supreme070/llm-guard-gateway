FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gateway gateway
COPY mock_upstream mock_upstream
COPY examples examples
RUN useradd -r -u 10001 app && mkdir -p /data && chown app /data
USER app
ENV AUDIT_LOG=/data/audit.jsonl
EXPOSE 8000
CMD ["uvicorn", "gateway.app:app", "--host", "0.0.0.0", "--port", "8000"]
