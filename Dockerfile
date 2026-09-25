FROM python:3.12-slim

WORKDIR /code

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Module 27: itsdangerous (dipakai SessionMiddleware) di layer sendiri supaya layer
# requirements.txt di atas (torch/sentence-transformers yang besar) tetap kena cache.
RUN pip install --no-cache-dir --timeout 120 --retries 10 itsdangerous==2.2.0

COPY app ./app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
