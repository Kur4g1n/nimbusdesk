FROM python:3.11-slim@sha256:a3ab0b966bc4e91546a033e22093cb840908979487a9fc0e6e38295747e49ac0
WORKDIR /app
RUN pip install --no-cache-dir psycopg==3.2.9 psycopg-binary==3.2.9 typing-extensions==4.13.2
COPY *.py config.json ./
COPY data data
COPY tools tools
ENV PYTHONUNBUFFERED=1
