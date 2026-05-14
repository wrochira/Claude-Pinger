FROM python:3.12-slim

WORKDIR /app

COPY pinger.py .

# tzdata is needed for IANA timezone names (e.g. Europe/London)
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends tzdata \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

CMD ["python", "pinger.py"]
