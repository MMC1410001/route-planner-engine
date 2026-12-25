# ---- Base image ----
FROM python:3.11

# ---- OS deps (kept minimal) ----
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
  && rm -rf /var/lib/apt/lists/*

# ---- App user (non-root) ----
RUN useradd -m appuser
WORKDIR /app

# ---- Python env ----
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# ---- Install deps first (better caching) ----
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# ---- Copy app ----
COPY . /app

# ---- Permissions ----
RUN chown -R appuser:appuser /app
USER appuser

# ---- Streamlit defaults ----
EXPOSE 8501

# Streamlit config: listen on all interfaces inside container
CMD ["streamlit", "run", "route_main_1.py", "--server.address=0.0.0.0", "--server.port=8501"]
