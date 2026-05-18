FROM python:3.12-slim

WORKDIR /app

COPY pinger.py ./

RUN pip install --no-cache-dir tzdata

CMD ["python", "pinger.py"]
