# A recipe for a small computer image that runs the app the same way everywhere.
FROM python:3.13-slim

WORKDIR /code
ENV PYTHONUNBUFFERED=1

# Packages first: they change rarely, so Docker can reuse this step.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY samples samples

# Run as an ordinary user, not an administrator.
RUN useradd --no-create-home runner
USER runner

# The host picks the port. 8000 is used if it doesn't.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
