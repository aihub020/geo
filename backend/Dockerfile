FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

COPY requirements/base.txt ./requirements/base.txt
RUN unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy; \
    pip install --no-cache-dir -i ${PIP_INDEX_URL} -r requirements/base.txt

COPY alembic.ini ./alembic.ini
COPY app ./app

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
