FROM python:3.9-slim

WORKDIR /app

COPY requirements.txt* ./

RUN apt-get update && \
    apt-get install -y --no-install-recommends libgomp1 && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir fastapi uvicorn[standard]

RUN if [ -f requirements.txt ]; then pip install --no-cache-dir -r requirements.txt; fi

# Run the backend as the laptop user (build_run.sh passes its user and group id),
# so the result files it writes into the mounted /app/tmp belong to that user, not root.
ARG USER_ID=1000
ARG GROUP_ID=1000
RUN (groupadd --gid "$GROUP_ID" scalereval || true) && \
    (useradd --uid "$USER_ID" --gid "$GROUP_ID" --create-home scalereval || true) && \
    chown "$USER_ID:$GROUP_ID" /app

COPY --chown=${USER_ID}:${GROUP_ID} . .

USER ${USER_ID}:${GROUP_ID}

EXPOSE 10001

CMD ["uvicorn", "Fastapitest:app", "--reload", "--host", "0.0.0.0", "--port", "10001"]