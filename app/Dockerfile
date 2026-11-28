FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt requirements-extras.txt ./
ARG EXTRAS=false
RUN pip install -r requirements.txt \
 && if [ "$EXTRAS" = "true" ]; then pip install -r requirements-extras.txt; fi
COPY *.py ./
COPY static ./static
USER 10001
EXPOSE 8000
# The New Relic agent is attached here, not in the code. It is configured
# entirely by NEW_RELIC_* environment variables (see docker-compose.yml).
ENTRYPOINT ["newrelic-admin", "run-program"]
# One image, two roles. docker-compose.yml starts it twice:
#   web   : uvicorn frontend:app   (the page, passes requests on to the agent)
#   agent : uvicorn agent:app      (carries out chats and actions with the model)
CMD ["uvicorn", "agent:app", "--host", "0.0.0.0", "--port", "8000"]
