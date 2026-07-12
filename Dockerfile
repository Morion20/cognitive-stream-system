FROM python:3.11-slim

# Avoid interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# System deps for websockets/build tools if needed
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc build-essential git curl \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project
COPY . /app

# Expose port used by the app
EXPOSE 8000

# Default to starting the app in Telegram mode; can be overridden
CMD ["python", "run.py", "--telegram"]
