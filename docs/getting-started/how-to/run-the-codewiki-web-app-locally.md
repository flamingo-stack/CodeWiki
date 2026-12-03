# How to Run the CodeWiki Web App Locally

This guide shows a developer or technical user how to start the CodeWiki web application on their own machine and submit a GitHub repository through its web form to generate documentation.

## Prerequisites

Before you start, check that you have:

- **Python 3.12 or later** installed and available on your command line (CodeWiki's project configuration requires `>=3.12`).
- **Git** installed, since CodeWiki clones repositories you submit.
- **Node.js (version 14 or later)** installed. CodeWiki's build configuration lists Node.js as a required external build dependency, used for validating Mermaid diagrams in generated documentation.
- The CodeWiki source code checked out locally, for example by running:

```bash
git clone https://github.com/flamingo-stack/CodeWiki.git
cd CodeWiki
```

- Python dependencies installed from the repository's `requirements.txt` file (for example, inside a virtual environment, using `pip install -r requirements.txt`). The material does not show the exact virtual-environment commands, so set one up the way you normally do for a Python project.
- A free TCP port available on your machine. By default the app binds to port `8000`.
- Outbound network access, since the app clones GitHub repositories you submit and calls out to language-model providers for documentation generation. The material does not list which API keys or environment variables are required for that generation step, so you will need to refer to your own environment configuration for those provider credentials.

## Steps

1. Open a terminal and change into the root of your local `CodeWiki` checkout.
2. Start the application by running `python codewiki/run_web_app.py` — this calls the web app's `main()` entry point, which ensures the output directories exist, starts the background worker, and then launches the Uvicorn server.
3. (Optional) Pass `--host` to choose a different bind address — the default is `127.0.0.1`.
4. (Optional) Pass `--port` to choose a different port — the default is `8000`.
5. (Optional) Pass `--debug` to run the server with debug-level logging, or `--reload` to enable auto-reload while you edit the code.
6. Watch the terminal for the startup banner. It prints the server URL, the cache directory path, and the temp directory path, followed by "Press Ctrl+C to stop the server".
7. Open a web browser and navigate to the printed server URL (by default `http://127.0.0.1:8000`).
8. On the main page, find the form for submitting a GitHub repository. Enter a GitHub repository URL into the repository URL field.
9. (Optional) Enter a specific commit ID into the commit ID field if you want documentation generated for that commit rather than the repository's default state.
10. Click the form's submit button to add the repository to the processing queue.
11. Read the message shown back on the page: a success message includes the generated Job ID (for example, "Repository added to processing queue! Job ID: ..."), while an error message explains what to fix (such as an empty or invalid URL).
12. Check the job's progress either by watching the "Recent Jobs" list on the main page, or by requesting its status at `/api/job/{job_id}` in the browser, where `{job_id}` is the Job ID shown after submission.
13. Once the job status is "completed", view the generated documentation by navigating to `/docs/{job_id}` in the browser — this redirects you to the static documentation viewer for that job.
14. Stop the server when finished by pressing `Ctrl+C` in the terminal where it is running; the terminal will print "Server stopped" and the background worker will stop.

## Expected Result

- The terminal shows the startup banner:

```text
🚀 CodeWiki Web Application starting...
🌐 Server running at: http://127.0.0.1:8000
📁 Cache directory: ...
🗂️  Temp directory: ...

Press Ctrl+C to stop the server
```

- The browser shows the main page with the repository-submission form and, once jobs have been run, a "Recent Jobs" list of up to 100 recent entries.
- After a successful submission, the page displays a success message that includes the Job ID, for example: "Repository added to processing queue! Job ID: owner--repo".
- If the repository was already cached, the page instead shows: "Documentation found in cache! Redirecting to view...".
- Navigating to `/docs/{job_id}` for a completed job redirects you to the static documentation viewer, where the generated Markdown pages are rendered.
- Pressing `Ctrl+C` prints "👋 Server stopped" and the process exits.

## Troubleshooting

- **"Please enter a GitHub repository URL"** — the repository URL field was left empty. Enter a URL before submitting the form again.
- **"Please enter a valid GitHub repository URL"** — the text entered is not recognized as a valid GitHub repository URL. Check for typos and resubmit.
- **"Repository is already being processed (Job ID: ...)"** — the same repository is already queued or processing. Wait for that job to finish, or check its status at `/api/job/{job_id}`.
- **"Repository recently failed processing. Please wait a few minutes before retrying (Job ID: ...)"** — the repository failed recently and is in a cooldown period. Wait a few minutes before submitting it again.
- **"Failed to add repository to queue: ..."** — an unexpected error occurred while queuing the job; the message includes the underlying error detail.
- **A "Job not found" error when checking `/api/job/{job_id}` or `/docs/{job_id}`** — the Job ID does not match any known job. Double-check the Job ID shown after submission.
- **"Documentation not available" when visiting `/docs/{job_id}`** — the job exists but has not completed successfully yet, or no documentation path was recorded. Wait for the job to reach "completed" status before retrying.
- **"Documentation files not found"** — the job is marked completed, but its documentation files are missing on disk. The material does not describe a recovery step for this beyond resubmitting the repository.

> If you prefer not to install Python dependencies directly on your machine, CodeWiki also ships a Docker Compose setup; see the separate guide on running CodeWiki with Docker Compose for that alternative path.
