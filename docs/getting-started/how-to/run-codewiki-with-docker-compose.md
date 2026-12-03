# How to Run CodeWiki with Docker Compose

This guide shows a developer or operator how to build and start the CodeWiki web application in a container using Docker Compose, so it can be reached in a browser without installing Python dependencies locally.

## Prerequisites

- Docker and Docker Compose are installed on your machine (check with `docker --version` and `docker compose version`).
- You have a local clone of the repository: `git clone https://github.com/flamingo-stack/CodeWiki.git`.
- An external Docker network named `codewiki-network` can be created (the Compose file expects this network to already exist rather than creating it for you).
- A `.env` file exists at the root of the repository (one level above the `docker/` folder), since `docker/docker-compose.yml` loads environment variables from `../.env`. The material does not show the exact variables this file must contain; set the values your model provider and configuration require.
- Port `8000` is free on your host, unless you plan to override it with the `APP_PORT` environment variable.
- If you intend to let the container access private Git repositories over SSH, your SSH keys are available under `~/.ssh` on the host, since this directory is mounted into the container.

## Steps

1. Open a terminal and change into the `docker` directory of your clone: `cd docker`.
2. Create the external Docker network the Compose file depends on, if it does not already exist, using a command such as `docker network create codewiki-network`.
3. Confirm the `.env` file referenced by `docker/docker-compose.yml` exists at the repository root (`../.env` relative to the `docker` folder) and contains the configuration your run needs.
4. Build and start the service by running `docker compose up --build` from inside the `docker` directory (add `-d` to run it in the background).
5. Wait for the `codewiki` container to report as healthy — Docker Compose runs the built-in health check, which calls `http://localhost:8000/` inside the container every 30 seconds.
6. Open a web browser and navigate to `http://localhost:8000` (or to `http://localhost:${APP_PORT}` if you set a custom `APP_PORT` value in your `.env` file).
7. Stop the stack when you are done by pressing `Ctrl+C` in the terminal running `docker compose up`, or by running `docker compose down` from the `docker` directory.

## Expected Result

- The build step pulls the `python:3.12-slim` base image, installs system packages (`git`, `curl`, `nodejs`, `npm`), installs the Python dependencies from `requirements.txt`, and copies the `codewiki` application code into the image.
- The container starts the command `python codewiki/run_web_app.py --host 0.0.0.0 --port 8000`, and the terminal shows the `codewiki` container's log output.
- Running `docker ps` shows a container named `codewiki` whose status eventually reads healthy, based on the Dockerfile and Compose health check hitting `http://localhost:8000/`.
- Visiting `http://localhost:8000` in a browser reaches the CodeWiki web application.
- Generated output persists on your host under the repository's `output` directory, because `docker/docker-compose.yml` mounts `../output` into `/app/output` in the container.

## Troubleshooting

- **Container exits immediately or restarts in a loop**: `docker/docker-compose.yml` sets `restart: unless-stopped`, so a failing container will keep restarting; check the logs with `docker compose logs codewiki` from the `docker` directory.
- **`network codewiki-network not found` (or similar network error) when running `docker compose up`**: the Compose file declares the `net` network as `external: true` with the name `codewiki-network`, so it must already exist — create it first with `docker network create codewiki-network`.
- **Health check never turns healthy**: the health check calls `curl -f http://localhost:8000/` inside the container with a 20-second start period, a 30-second interval, and 3 retries; if it keeps failing, check the application logs for startup errors, since the material does not document specific error messages the web app itself emits.
- **Port already in use**: if port `8000` is occupied on your host, set `APP_PORT` in your `.env` file to a different value — `docker/docker-compose.yml` maps `${APP_PORT:-8000}:8000`.
- **Missing or incomplete `.env` file**: since `env_file: ../.env` is required by the Compose service, a missing file will prevent the expected environment variables from being passed into the container; the material does not list which variables are mandatory, so consult your own environment configuration for the values your model provider requires.
