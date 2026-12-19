# Legal Case Analysis System

Comprehensive legal case processing and analysis system with multiple AI-powered modules.

For a new laptop, follow [NEW_LAPTOP_SETUP.md](NEW_LAPTOP_SETUP.md).
It includes the Windows dependency snapshots and current installation commands.
The legacy setup, stop and port-check scripts mentioned below are not included.

## Quick Start

### 1. Initial Setup

Run the setup script to initialize the environment:

```batch
setup.bat
```

This will:
- Create Python virtual environment
- Install all backend dependencies
- Install frontend dependencies
- Create .env template files

### 2. Configure API Keys

Copy `.env.example` to `.env` in the repository root, then add the required
API credentials there. All Python backend services load this single file.

### 3. Start All Services

```batch
start_all.bat
```

This starts:
- Main Backend (Port 8000)
- Research Backend (Port 8001)
- Legal QA Backend (Port 8002)
- Summary Backend (Port 8003)
- Document Retrieval Backend (Port 8004)
- Frontend (Port 5173)

Access the application at: http://localhost:5173

### 4. Stop All Services

```batch
stop_all.bat
```

## Utility Scripts

### Check Port Status

```batch
check_ports.bat
```

Shows which ports are currently in use and their process IDs.

## Manual Start (for development)

If you prefer to start services individually:

### Backend Services

```batch
# Activate virtual environment first
venv\Scripts\activate

# Terminal 1 - Main Backend
cd backend
python api.py

# Terminal 2 - Research Backend
cd rbackend
python backend.py

# Terminal 3 - Legal QA Backend (Port 8002)
cd Legal_QA\legal-qa-system\backend
python app.py

# Terminal 4 - Summary Backend
cd Legal_Summary\backend
python app.py

# Terminal 5 - Document Retrieval Backend
cd indiankanoon-mcp\ui
python app.py
```

### Frontend

```batch
# Terminal 6 - Frontend (Port 5173)
cd front-end
npm run dev
```

### Running Legal QA Backend & Frontend Together

To run the **Legal QA System** specifically:
1. **Start the Legal QA Backend**:
   ```powershell
   venv\Scripts\activate
   cd "Legal_QA\legal-qa-system\backend"
   python app.py
   ```
   *Binds to `http://0.0.0.0:8002` (Flask).*

2. **Start the Frontend**:
   ```powershell
   cd front-end
   npm run dev
   ```
   *Runs on `http://localhost:5173`.*

3. Open your browser and navigate to:
   - `http://localhost:5173/legal-qa`

## Port Reference

| Service | Port | URL |
|---------|------|-----|
| Main Backend | 8000 | http://localhost:8000 |
| Research Backend | 8001 | http://localhost:8001 |
| Legal QA Backend | 8002 | http://localhost:8002 |
| Summary Backend | 8003 | http://localhost:8003 |
| Document Retrieval Backend | 8004 | http://localhost:8004 |
| Evaluation Service | 8005 | http://localhost:8005 |
| Frontend | 5173 | http://localhost:5173 |


