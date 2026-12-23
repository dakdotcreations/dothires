FROM python:3.14-slim AS build
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.13.9
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.14-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd --gid 10001 dothires && useradd --uid 10001 --gid 10001 --create-home dothires \
    && mkdir -p private config static/staticfiles \
    && chown -R dothires:dothires private config static
COPY --from=build /app/.venv /app/.venv
COPY . .
USER dothires
RUN SECRET_KEY=collectstatic MFA_KEY=collectstatic python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["gunicorn","scaffold.wsgi:application","--bind=0.0.0.0:8000","--workers=2","--threads=3","--timeout=150","--access-logfile=-"]
