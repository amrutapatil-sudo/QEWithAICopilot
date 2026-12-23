# Digital Bookstore Capstone

The existing application is a Python/FastAPI bookstore backend with a static HTML frontend. Start it from the repository root:

```powershell
python -m pip install -r app\Book_Store\Requirements.txt
cd app\Book_Store
python main.py
```

The catalog search filters books by title, author, and description. Checkout in the browser UI requires a demo sign-in using an email address; it does not authenticate users or secure the API. Do not enter real credentials. The order endpoint remains directly accessible to API clients.

The approval-gated Agentic SDLC runtime is under [app/sdlc_ai](app/sdlc_ai/README.md). Install its dependencies and run a workflow from the repository root:

```powershell
python -m pip install -r app\sdlc_ai\requirements.txt -r app\Book_Store\Requirements.txt
python -m app.sdlc_ai.cli run --request "Describe the enhancement"
```

The workflow persists its plan, design, test/build artifacts, handover envelopes, approvals, and event history under `app\sdlc_ai\reports\runs\`. See the [SDLC runtime README](app/sdlc_ai/README.md) for resume, approval, and local deployment commands.
