FROM python:3.11-slim
WORKDIR /app
COPY requirements-serve.txt constraints.txt /app/
RUN pip install --no-cache-dir -r /app/requirements-serve.txt
COPY . /app
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
HEALTHCHECK --interval=15s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "dataflow.serve.app:app", "--host", "0.0.0.0", "--port", "8000"]
