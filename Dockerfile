# Playwright's official Python image has Chromium + all system deps pre-installed
FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy

WORKDIR /app

# Install Python deps first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install only the Chromium browser (already has system deps)
RUN playwright install chromium

# Copy application code
COPY . .

# Create directories for runtime data
RUN mkdir -p uploads logs

# Railway injects PORT at runtime; default 8000 for local
ENV PORT=8000
ENV HEADLESS=true

EXPOSE 8000

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT}"]
