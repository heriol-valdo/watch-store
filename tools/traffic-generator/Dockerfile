FROM python:3.12-slim
RUN pip install --no-cache-dir httpx==0.27.2 confluent-kafka==2.5.3 asyncpg==0.29.0
WORKDIR /app
COPY *.py ./
CMD ["python", "generate.py"]
