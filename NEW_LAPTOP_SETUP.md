# New laptop setup

Repository: https://github.com/Lihatech/IK-legal-system

## 1. Install prerequisites

Install Git, Python 3.13 (64-bit), and Node.js 22 with npm on Windows.
The source laptop uses Python 3.13.0 and Node.js 22.17.0.
Sign into GitHub with an account that can access the LIHATECH repository.
Using the same Codex account does not transfer project files or credentials.

## 2. Clone the project

Open PowerShell in the folder where you want to keep the project:

```powershell
git clone https://github.com/Lihatech/IK-legal-system.git
cd IK-legal-system
```

For later updates, run `git pull` from this folder.

## 3. Install dependencies

```powershell
py -3.13 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.windows-py313.txt
.\venv\Scripts\python.exe -m pip install --target agentic_ai/runtime/packages -r agentic_ai/requirements.windows-py313.txt
Push-Location front-end
npm ci
npm run build
Pop-Location
```

The Windows requirement snapshots record installed versions from the source
laptop; installation on a clean laptop still needs verification. Agentic AI
loads its separate package directory because its LangChain versions differ from
Evaluation. Do not install all module requirement files together in the base
virtual environment. The older root requirements file is not the migration lock.

## 4. Configure API keys

```powershell
Copy-Item .env.example .env
notepad .env
```

Enter the API keys privately. Never commit `.env` files. If the original laptop
has service-specific environment files, transfer them privately to the same
locations. Evaluation currently reads service-specific environment files.
To configure Evaluation from the same root values on a fresh installation:

```powershell
Copy-Item .env backend/.env
```

Do not overwrite separately restored environment files that contain different
service settings.

## 5. Restore existing documents and history if needed

The Git repository contains source code. API keys, uploaded documents, indexes,
vector metadata, saved answers, histories, source caches and runtime databases
must be transferred privately from the original laptop if you need existing work.
Stop services on the original laptop before backing up SQLite databases.
Restore data to matching project-relative locations. Keep backups. Recreate
`venv`, `front-end/node_modules` and `agentic_ai/runtime/packages` through the
installation steps above rather than copying them.

Relevant data includes QA uploads/stores/indexes, Research uploads/indexes,
`backend/Results`, `backend/case_index.json`, Summary history, root history,
Document Retrieval downloads, `evaluation` records/results/datasets/databases,
`agentic_ai/runtime` data, and `source_cache`.

Some saved records contain absolute paths. Keeping the same project path as the
source laptop can help; otherwise re-upload or re-index affected documents.
Embedding models may download on first use. OCR/PDF features may additionally
need Tesseract, Poppler or wkhtmltopdf installed and available on PATH.

## 6. Start the application

```powershell
.\start_all.bat
```

Open http://localhost:5173. Backend ports are 8000 through 8006.
The launcher opens service terminals; inspect them for startup/import errors.
Verify a new QA request, Summary, Evaluation and Agentic AI, plus any restored
history. The initial launch is not a verified clean-machine installation yet.

The README mentions root setup/stop/check-port batch files that are not present;
use the installation steps in this guide and the existing `start_all.bat`.

## Continue in Codex

Open the cloned project folder in Codex and ask:

> Read NEW_LAPTOP_SETUP.md and PROJECT_HANDOVER.md, check this laptop's setup,
> and help complete installation while preserving existing work.

The handover file describes implementation status and outstanding application
checks. No knowledge of a previous Git repository is needed to run this project.
