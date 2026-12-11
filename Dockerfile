FROM python:3.11-slim
WORKDIR /shop
COPY src /shop/src
ENV PYTHONPATH=/shop/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 23190
CMD ["python", "-m", "cuegrid", "--db", "/data/cuegrid.sqlite3", "serve", "--host", "0.0.0.0"]
