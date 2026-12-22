FROM python:3.12-slim

WORKDIR /app

COPY simulation.py baseline.py ./

ENV PYTHONUNBUFFERED=1

USER 10001:10001

EXPOSE 8001

CMD ["python", "simulation.py"]
