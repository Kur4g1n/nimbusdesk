FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir psycopg==3.2.9 psycopg-binary==3.2.9 typing-extensions==4.13.2
COPY *.py *.json ./
COPY data data
COPY tools tools
ENV PYTHONUNBUFFERED=1
