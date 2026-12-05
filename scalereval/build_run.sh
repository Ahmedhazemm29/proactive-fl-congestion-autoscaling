#!/bin/bash

# Set folder names for ScalerEval and frontend
ScalerEval_DIR="ScalerEval"
FRONTEND_DIR="K8sDashboard"

# Work from this script's folder (scalereval/), whatever folder it is started from
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || { echo "Failed to enter $SCRIPT_DIR"; exit 1; }

# Results folder on the laptop. The backend container sees it as /app/tmp,
# so every run's results stay on the laptop when the container is removed.
RESULTS_DIR="$SCRIPT_DIR/$ScalerEval_DIR/tmp"
mkdir -p "$RESULTS_DIR"

# Git commit of the code, saved in every run's run_info.json (the container has
# no .git folder). "-dirty" means code files differ from that commit
# (changes under ScalerEval/tmp/, the results, do not count).
GIT_COMMIT="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
if [ -n "$(git status --porcelain -- . ":(exclude)$ScalerEval_DIR/tmp" 2>/dev/null)" ]; then
    GIT_COMMIT="$GIT_COMMIT-dirty"
fi
echo "Git commit of this build: $GIT_COMMIT"

# Enter ScalerEval directory and perform build and run
echo "Entering ScalerEval directory: $ScalerEval_DIR"
cd "$ScalerEval_DIR" || { echo "Failed to enter ScalerEval directory: $ScalerEval_DIR"; exit 1; }

# Build ScalerEval Docker image. The backend runs as the laptop user (same user
# and group id), so the files it writes into the results folder belong to that user.
echo "Building ScalerEval image..."
docker build --build-arg USER_ID="$(id -u)" --build-arg GROUP_ID="$(id -g)" -t scalereval .

# Go back to parent directory
cd ..

# Enter frontend directory and perform build and run
echo "Entering frontend directory: $FRONTEND_DIR"
cd "$FRONTEND_DIR" || { echo "Failed to enter frontend directory: $FRONTEND_DIR"; exit 1; }

# Build frontend Docker image
echo "Building frontend image..."
docker build -t frontend-app .

# Run frontend container
echo "Running frontend container..."
docker run -d -p 127.0.0.1:10000:10000 --name frontend frontend-app

# Run ScalerEval container, with the laptop's results folder mounted at /app/tmp
echo "Running ScalerEval container..."
docker run -d -p 127.0.0.1:10001:10001 --name scalereval \
    -v "$RESULTS_DIR:/app/tmp" \
    -e SCALEREVAL_GIT_COMMIT="$GIT_COMMIT" \
    scalereval
docker network connect minikube scalereval

# Go back to parent directory
cd ..

echo "All operations completed. You can open http://localhost:10000"
