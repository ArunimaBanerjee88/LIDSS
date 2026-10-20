FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir --default-timeout=300 -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "run_dashboard.py", "--server.address", "0.0.0.0", "--server.port", "8000"]