from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
import sys
import uuid
from time import perf_counter as _eval_clock
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'evaluation'))
from capture import bind_ids as _eval_ids, record as _eval_record, local_collection as _eval_collection
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")
# Handle both old and new versions of openai package
try:
    from openai import OpenAI
except ImportError:
    # Fallback for older versions (pre-1.0)
    import openai
    # Create a compatibility wrapper
    class OpenAI:
        def __init__(self, api_key=None):
            if api_key:
                openai.api_key = api_key
            self.chat = self
            self.completions = self
        
        def create(self, model, messages, **kwargs):
            return openai.ChatCompletion.create(
                model=model,
                messages=messages,
                **kwargs
            )
import pdfplumber
# Handle docx import - ensure correct package is installed
try:
    import docx
except ModuleNotFoundError as e:
    if "exceptions" in str(e):
        raise ImportError(
            "Wrong 'docx' package installed. Please run:\n"
            "  pip uninstall docx\n"
            "  pip install python-docx"
        ) from e
    raise
import io
import os
import json
import asyncio
import concurrent.futures
from dotenv import load_dotenv
import uvicorn
from typing import List, Dict, Any, Optional, Tuple
import hashlib
import re
# Handle faiss import - ensure correct package is installed
try:
    import faiss
except ModuleNotFoundError:
    raise ImportError(
        "FAISS package not installed. Please run:\n"
        "  pip install faiss-cpu\n"
        "Or if you have CUDA GPU:\n"
        "  pip install faiss-gpu"
    )
import numpy as np
from datetime import datetime
import logging
from pydantic import BaseModel
import requests
from bs4 import BeautifulSoup
from fastapi.background import BackgroundTasks
import threading
from threading import Event

from logger_setup import get_logger

# Configure logging
logger = get_logger(__name__)

# Load environment variables
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

# Global state
last_save_time = datetime.now()
SAVE_INTERVAL_SECONDS = 60
backend_ready = False

# API Configuration
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError("🚨 OpenAI API Key is missing!")

client = OpenAI(api_key=OPENAI_API_KEY)

# Vector database setup
EMBEDDING_DIM = 1536
vector_index = faiss.IndexFlatL2(EMBEDDING_DIM)
vector_metadata = {}
query_cache = {}

# File paths for persistent storage
REMARKS_FILE = "remarks.json"
VECTOR_METADATA_FILE = "vector_metadata.json"
QUERY_CACHE_FILE = "query_cache.json"
FAISS_INDEX_FILE = "vector_index.faiss"

# Constants
DOC_SIMILARITY_THRESHOLD = 0.9
QUERY_SIMILARITY_THRESHOLD = 0.75
IK_API_URL = "https://api.indiankanoon.org/search/"

STOPWORDS = {
    'the', 'be', 'to', 'of', 'and', 'a', 'in', 'that', 'have', 'i',
    'it', 'for', 'not', 'on', 'with', 'he', 'as', 'you', 'do', 'at',
    'this', 'but', 'his', 'by', 'from', 'they', 'we', 'say', 'her',
    'she', 'or', 'an', 'will', 'my', 'one', 'all', 'would', 'there'
}

class RemarkRequest(BaseModel):
    file_hash: str
    remark: str

def background_save_data():
    """Background task to save vector data to disk"""
    try:
        save_vector_metadata()
        save_query_cache()
        save_faiss_index()
        logger.info("✅ Background save completed")
    except Exception as e:
        logger.error(f"❌ Error in background save: {str(e)}", exc_info=True)

def init_backend_async():
    """Initialize backend components in background thread"""
    global backend_ready, vector_metadata, query_cache, vector_index
    
    try:
        logger.info("🔄 Starting backend initialization...")
        vector_metadata = load_vector_metadata()
        query_cache = load_query_cache()
        logger.info(f"📚 Loaded {len(vector_metadata)} documents")
        load_faiss_index()
        backend_ready = True
        logger.info("✅ Backend initialization complete!")
    except Exception as e:
        logger.error(f"❌ Error during initialization: {str(e)}", exc_info=True)
        backend_ready = True

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for FastAPI"""
    logger.info("🚀 FastAPI startup")
    init_thread = threading.Thread(target=init_backend_async, daemon=True)
    init_thread.start()
    yield
    logger.info("🛑 FastAPI shutdown")
    background_save_data()

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== Data Persistence ====================

def load_remarks() -> Dict[str, Dict[str, str]]:
    try:
        if os.path.exists(REMARKS_FILE):
            with open(REMARKS_FILE, "r") as f:
                return json.load(f)
        return {}
    except Exception as e:
        logger.error(f"Error loading remarks: {str(e)}", exc_info=True)
        return {}

def save_remarks(remarks: Dict[str, Dict[str, str]]) -> None:
    try:
        with open(REMARKS_FILE, "w") as f:
            json.dump(remarks, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving remarks: {str(e)}", exc_info=True)

def load_vector_metadata() -> Dict[str, Dict[str, Any]]:
    try:
        if os.path.exists(VECTOR_METADATA_FILE):
            with open(VECTOR_METADATA_FILE, "r") as f:
                data = json.load(f)
                for meta in data.values():
                    if 'embedding' in meta:
                        del meta['embedding']
                return data
        return {}
    except Exception as e:
        logger.error(f"Error loading vector metadata: {str(e)}", exc_info=True)
        return {}

def save_vector_metadata() -> None:
    try:
        data_to_save = {}
        for file_hash, meta in vector_metadata.items():
            meta_copy = meta.copy()
            if 'embedding' in meta_copy:
                del meta_copy['embedding']
            data_to_save[file_hash] = meta_copy
        with open(VECTOR_METADATA_FILE, "w") as f:
            json.dump(data_to_save, f, indent=2)
        logger.info(f"✅ Saved {len(data_to_save)} documents")
    except Exception as e:
        logger.error(f"Error saving vector metadata: {str(e)}", exc_info=True)

def load_query_cache() -> Dict[str, Dict[str, Any]]:
    try:
        if os.path.exists(QUERY_CACHE_FILE):
            with open(QUERY_CACHE_FILE, "r") as f:
                data = json.load(f)
                for query, cache in data.items():
                    if 'embedding' in cache:
                        del cache['embedding']
                return data
        return {}
    except Exception as e:
        logger.error(f"Error loading query cache: {str(e)}", exc_info=True)
        return {}

def save_query_cache() -> None:
    try:
        data_to_save = {}
        for query, cache in query_cache.items():
            cache_copy = cache.copy()
            if 'embedding' in cache_copy:
                del cache_copy['embedding']
            data_to_save[query] = cache_copy
        with open(QUERY_CACHE_FILE, "w") as f:
            json.dump(data_to_save, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving query cache: {str(e)}", exc_info=True)

def save_faiss_index():
    try:
        faiss.write_index(vector_index, FAISS_INDEX_FILE)
        logger.info(f"✅ Saved FAISS index")
    except Exception as e:
        logger.error(f"Error saving FAISS index: {str(e)}", exc_info=True)

def load_faiss_index():
    global vector_index, vector_metadata
    try:
        if os.path.exists(FAISS_INDEX_FILE):
            vector_index = faiss.read_index(FAISS_INDEX_FILE)
            logger.info(f"✅ Loaded FAISS index")
        else:
            vector_index = faiss.IndexFlatL2(EMBEDDING_DIM)
            logger.info("📝 Initialized new FAISS index")
        
        loaded_metadata = load_vector_metadata()
        if loaded_metadata:
            embeddings = []
            valid_hashes = []
            
            for file_hash, meta in loaded_metadata.items():
                try:
                    text_sample = meta.get('text', '')[:500]
                    if not text_sample:
                        continue
                    
                    embedding = generate_embedding(text_sample)
                    meta['embedding'] = embedding
                    loaded_metadata[file_hash] = meta
                    embeddings.append(embedding)
                    valid_hashes.append(file_hash)
                except Exception as e:
                    logger.warning(f"Could not process {file_hash}: {str(e)}")
                    continue
            
            vector_metadata = loaded_metadata
            if embeddings:
                vector_index = faiss.IndexFlatL2(EMBEDDING_DIM)
                vector_index.add(np.array(embeddings, dtype='float32'))
                logger.info(f"✅ Rebuilt FAISS with {len(embeddings)} embeddings")
        else:
            vector_metadata = {}
    except Exception as e:
        logger.error(f"Error loading FAISS: {str(e)}", exc_info=True)
        vector_index = faiss.IndexFlatL2(EMBEDDING_DIM)
        vector_metadata = {}

# ==================== Core Functions ====================

def generate_embedding(text: str) -> List[float]:
    try:
        response = client.embeddings.create(
            input=text[:2000],
            model="text-embedding-3-small"
        )
        return response.data[0].embedding
    except Exception as e:
        logger.error(f"Error generating embedding: {str(e)}", exc_info=True)
        return [0.0] * EMBEDDING_DIM

def query_llm(prompt: str, text: str, source: str = "document") -> str:
    try:
        # References and the final holding are often spread across a judgment.
        # Keep both the opening and concluding portions instead of silently
        # analysing only the first few pages.
        if len(text) <= 30000:
            analysis_text = text
        else:
            analysis_text = text[:15000] + "\n\n[... CONCLUDING PORTION ...]\n\n" + text[-15000:]
        
        legal_prompt = """Analyze this legal document and extract information in EXACTLY this JSON format. Extract all applicable items from the text. If none exist for a category, return an empty array []:
{
    "case_laws": [{"case_name": "name", "citation": "citation", "year": "year", "court": "court", "context": "context"}],
    "statutes": [{"statute_name": "name", "section": "section", "full_reference": "reference", "context": "context"}],
    "constitutional_provisions": [{"article": "article", "subject": "subject", "full_reference": "reference", "context": "context"}],
    "international_laws": [{"name": "name", "article": "article", "full_reference": "reference", "context": "context"}],
    "legal_principles": ["list", "all", "applicable", "principles"],
    "summary": "Brief summary"
}"""
        
        completion = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a legal analyst."},
                {"role": "user", "content": f"{legal_prompt}\n\nText:\n{analysis_text}"}
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=4000
        )
        content = completion.choices[0].message.content
        # Validate here so truncated or malformed model output uses the
        # extraction fallback instead of being cached as a successful empty
        # analysis by the route handler.
        json.loads(content)
        return content
    except Exception as e:
        logger.error(f"LLM Error: {str(e)}", exc_info=True)
        # Fallback regex-based extraction if LLM fails (e.g., due to invalid API key)
        import re
        
        # Extract case laws (Pattern: X v. Y)
        case_laws = []
        for match in re.finditer(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})\s+v\.?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})', text):
            case_name = match.group(0).strip().replace('\n', ' ')
            if not any(c["case_name"] == case_name for c in case_laws) and len(case_laws) < 10:
                case_laws.append({"case_name": case_name, "citation": "Extracted from text", "year": "N/A", "court": "Unknown", "context": f"Referenced in context: {text[max(0, match.start()-30):min(len(text), match.end()+30)]}..."})
                
        # Extract statutes (Pattern: Section X of Y Act)
        statutes = []
        for match in re.finditer(r'Section\s+(\d+[A-Za-z]?)\s+of\s+(?:the\s+)?([A-Za-z\s]+?(?:Act|Code|Constitution))', text, re.IGNORECASE):
            section = match.group(1)
            statute_name = match.group(2).strip().replace('\n', ' ')
            if not any(s["statute_name"] == statute_name for s in statutes) and len(statutes) < 10:
                statutes.append({"statute_name": statute_name, "section": section, "full_reference": match.group(0).replace('\n', ' '), "context": "Statutory reference found in document"})
                
        # Extract constitutional provisions (Pattern: Article X)
        constitutional_provisions = []
        for match in re.finditer(r'Article\s+(\d+[A-Za-z]?(?:\(\d+\))?)', text, re.IGNORECASE):
            article = match.group(1)
            if not any(c["article"] == article for c in constitutional_provisions) and len(constitutional_provisions) < 5:
                constitutional_provisions.append({"article": article, "subject": "Constitutional Right", "full_reference": match.group(0), "context": "Mentioned in document"})
        
        principle_terms = [
            "natural justice", "audi alteram partem", "nemo judex in causa sua",
            "rule against bias", "procedural fairness", "rule of law"
        ]
        legal_principles = [term for term in principle_terms if term.lower() in text.lower()]

        fallback_json = {
            "summary": "Analysis completed via rule-based fallback system (LLM service unavailable). Extracted legal references automatically.",
            "case_laws": case_laws,
            "statutes": statutes,
            "constitutional_provisions": constitutional_provisions,
            "international_laws": [],
            "legal_principles": legal_principles,
            "error": str(e)
        }
        return json.dumps(fallback_json)

def extract_text_from_pdf(content: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            with concurrent.futures.ThreadPoolExecutor() as executor:
                texts = list(executor.map(lambda page: page.extract_text() or "", pdf.pages))
        return "\n".join(texts).strip()
    except Exception as e:
        return f"Error: {str(e)}"

def extract_text_from_docx(content: bytes) -> str:
    try:
        doc = docx.Document(io.BytesIO(content))
        return "\n".join([para.text for para in doc.paragraphs]).strip()
    except Exception as e:
        return f"Error: {str(e)}"

async def extract_text(file: UploadFile) -> str:
    content = await file.read()
    fname = (file.filename or '').lower()
    if fname.endswith('.pdf'):
        return extract_text_from_pdf(content)
    elif fname.endswith('.docx'):
        return extract_text_from_docx(content)
    else:
        return "Error: Unsupported file type"

def scrape_webpage(url: str) -> Optional[str]:
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            return None
        soup = BeautifulSoup(response.text, 'html.parser')
        for element in soup(['script', 'style', 'nav', 'footer']):
            element.decompose()
        body = soup.find('body')
        if not body:
            return None
        text = body.get_text(separator=' ', strip=True)
        text = re.sub(r'\s+', ' ', text).strip()
        return text[:15000] if text else None
    except Exception as e:
        logger.warning(f"Scrape error: {str(e)}")
        return None

def preprocess_query_terms(query: str) -> Tuple[List[str], List[str]]:
    critical_patterns = [
        r'section\s+\d+', r'article\s+\d+', r'\d{4}\s+(?:Act|Law)',
        r'v[s]?\.', r'\b(?:19|20)\d{2}\b'
    ]
    
    critical_terms = []
    for pattern in critical_patterns:
        matches = re.finditer(pattern, query, re.IGNORECASE)
        critical_terms.extend(match.group().strip() for match in matches)
    
    critical_terms = list(set(critical_terms))
    non_critical_terms = [w.strip() for w in query.split() 
                         if len(w.strip()) > 2 and w.strip().lower() not in STOPWORDS]
    
    return critical_terms, non_critical_terms

def is_law_related_query(query: str) -> bool:
    legal_keywords = [
        'case', 'court', 'law', 'legal', 'statute', 'section', 'article', 'constitution', 
        'criminal', 'civil', 'ipc', 'petition', 'rights', 'tax', 'appeal', 'reassessment', 
        'assessment', 'negligence', 'compensation', 'murder', 'bail', 'dowry', 'harassment', 
        'service', 'promotion', 'seniority', 'anticipatory', 'vehicle', 'accident', 'acquisition', 
        'market value', 'contempt', 'jurisdiction', 'consumer', 'deficiency', 'examination', 
        'accused', 'statement', 'mandamus', 'writ', 'arbitration', 'award', 'dishonour', 'cheque', 
        'negotiable', 'instrument', 'child', 'witness', 'testimony', 'pocso', 'rape', 'victim', 
        'corroboration', 'natural justice', 'hearing', 'locus standi', 'public interest', 'litigation', 
        'pil', 'income', 'property', 'divorce', 'marriage', 'custody', 'adoption', 'contract', 
        'agreement', 'breach', 'damages', 'fraud', 'forgery', 'cheating', 'trespass', 'injunction', 
        'specific relief', 'tenant', 'eviction', 'rent', 'lease', 'license', 'mortgage', 'partnership', 
        'company', 'incorporation', 'shares', 'dividend', 'liquidation', 'insolvency', 'bankruptcy', 
        'debt', 'recovery', 'tribunal', 'commission', 'police', 'fir', 'investigation', 'charge sheet', 
        'trial', 'evidence', 'proof', 'burden', 'presumption', 'estoppel', 'res judicata', 'warrant', 
        'summons', 'arrest', 'remand', 'jail', 'prison', 'parole', 'furlough', 'probation', 'offence', 
        'crime', 'penalty', 'fine', 'imprisonment', 'pardon', 'commutation', 'remission'
    ]
    query_lower = query.lower()
    return any(keyword in query_lower for keyword in legal_keywords)

def check_term_matches(text: str, critical_terms: List[str], non_critical_terms: List[str]) -> Tuple[bool, float]:
    text = text.lower()
    
    if not critical_terms:
        critical_score = 1.0
    else:
        critical_matches = sum(1 for term in critical_terms if term.lower() in text)
        critical_score = critical_matches / len(critical_terms) if critical_matches > 0 else 0.5
    
    if not non_critical_terms:
        non_critical_score = 1.0
    else:
        non_critical_matches = sum(1 for term in non_critical_terms if term.lower() in text)
        non_critical_score = max(0.3, non_critical_matches / len(non_critical_terms))
    
    final_score = (critical_score * 0.7) + (non_critical_score * 0.3)
    return True, final_score

def find_similar_document(text: str) -> Optional[str]:
    if vector_index.ntotal == 0:
        return None
    try:
        text_embedding = generate_embedding(text[:1000])
        query_vector = np.array([text_embedding], dtype='float32')
        k = min(3, vector_index.ntotal)
        distances, indices = vector_index.search(query_vector, k)
        for i, idx in enumerate(indices[0]):
            if idx >= 0 and idx < len(vector_metadata):
                file_hash = list(vector_metadata.keys())[idx]
                similarity = 1 - (distances[0][i] / 2)
                if similarity >= DOC_SIMILARITY_THRESHOLD:
                    return file_hash
    except Exception as e:
        logger.warning(f"Similar doc error: {str(e)}")
    return None

def rebuild_vector_index() -> None:
    """Rebuild FAISS so its row order stays aligned with vector_metadata."""
    global vector_index, vector_metadata

    rebuilt_metadata = {}
    embeddings = []
    for file_hash, meta in vector_metadata.items():
        text = meta.get("text", "")
        if not text:
            logger.warning("Skipping vector record %s because it has no text", file_hash)
            continue

        embedding = meta.get("embedding") or generate_embedding(text[:500])
        meta["embedding"] = embedding
        rebuilt_metadata[file_hash] = meta
        embeddings.append(embedding)

    vector_metadata = rebuilt_metadata
    vector_index = faiss.IndexFlatL2(EMBEDDING_DIM)
    if embeddings:
        vector_index.add(np.array(embeddings, dtype="float32"))

def save_to_vector_db(file_hash: str, filename: str, text: str, analysis: Dict[str, Any], source: str = "document", url: str = None) -> None:
    try:
        embedding = generate_embedding(text[:500])
        is_update = file_hash in vector_metadata
        vector_metadata[file_hash] = {
            "filename": filename,
            "text": text,
            "analysis": analysis,
            "timestamp": datetime.now().isoformat(),
            "embedding": embedding,
            "source": source,
            "url": url
        }
        if is_update:
            # Replacing a failed/empty cached analysis must replace its vector,
            # not append an extra FAISS row for the same metadata key.
            rebuild_vector_index()
        else:
            vector_index.add(np.array([embedding], dtype="float32"))
        logger.info(f"✅ Saved '{filename}' to vector DB")
    except Exception as e:
        logger.error(f"Save error: {str(e)}", exc_info=True)

def semantic_search(query: str, k: int = 5) -> List[Dict[str, Any]]:
    if vector_index.ntotal == 0:
        return []
    
    try:
        query_embedding = generate_embedding(query)
        query_vector = np.array([query_embedding], dtype='float32')
        if np.all(query_vector == 0) or np.linalg.norm(query_vector) < 1e-6:
            logger.warning("Query embedding is all zeros; skipping vector search")
            return []
        k = min(k, vector_index.ntotal)
        distances, indices = vector_index.search(query_vector, k)
        
        results = []
        for i, idx in enumerate(indices[0]):
            if 0 <= idx < len(vector_metadata):
                file_hash = list(vector_metadata.keys())[idx]
                meta = vector_metadata.get(file_hash)
                if meta:
                    confidence = max(0, min(100, 100 * (1 - distances[0][i])))
                    results.append({
                        "file_hash": file_hash,
                        "filename": meta.get("filename", "Unknown"),
                        "text": (meta.get("text", "")[:300] + "...") if meta.get("text") else "",
                        "analysis": meta.get("analysis", {}),
                        "confidence": float(confidence),
                        "source": meta.get("source", "document"),
                        "url": meta.get("url")
                    })
        
        return sorted(results, key=lambda x: x["confidence"], reverse=True)
    except Exception as e:
        logger.error(f"Semantic search error: {str(e)}", exc_info=True)
        return []

# ==================== API Endpoints ====================

@app.get("/api/health")
async def health_check():
    return {
        "status": "ready" if backend_ready else "initializing",
        "backend_ready": backend_ready,
        "documents": len(vector_metadata),
        "cached_queries": len(query_cache)
    }

@app.post("/api/remarks")
async def save_remark(request: RemarkRequest):
    try:
        remarks = load_remarks()
        remarks[request.file_hash] = {
            "remark": request.remark,
            "timestamp": datetime.now().isoformat()
        }
        save_remarks(remarks)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/analyze/legal")
async def analyze_legal_document(file: UploadFile = File(...), background_tasks: BackgroundTasks = None):
    global last_save_time
    
    try:
        text = await extract_text(file)
        if text.startswith("Error"):
            raise HTTPException(status_code=400, detail=text)
        
        file_hash = hashlib.md5(text.encode()).hexdigest()
        
        if file_hash in vector_metadata:
            cached_analysis = vector_metadata[file_hash].get("analysis") or {}
            cached_lists = (
                cached_analysis.get("case_laws", []),
                cached_analysis.get("statutes", []),
                cached_analysis.get("constitutional_provisions", []),
                cached_analysis.get("international_laws", []),
                cached_analysis.get("legal_principles", []),
            )
            # Do not permanently cache the old silent-failure shape where all
            # reference categories were empty.
            if not any(cached_lists):
                logger.warning("Cached analysis for %s is empty; reprocessing", file_hash)
            else:
                return JSONResponse({
                    "status": "already_exists",
                    "filename": vector_metadata[file_hash]["filename"],
                    "original_filename": file.filename,
                    "analysis": cached_analysis,
                    "file_hash": file_hash
                })
        
        analysis_text = query_llm("Analyze", text, source="document")
        
        try:
            analysis = json.loads(analysis_text)
        except json.JSONDecodeError as exc:
            logger.error("Reference analysis returned invalid JSON", exc_info=True)
            raise HTTPException(status_code=502, detail=f"Reference analysis returned invalid JSON: {exc}")
            
        # Deduplicate case laws
        if "case_laws" in analysis and isinstance(analysis["case_laws"], list):
            import re
            
            def normalize_name(name):
                if not name: return ""
                n = str(name).lower()
                n = re.sub(r'\b(v\.?|vs\.?|versus)\b', ' v ', n)
                n = re.sub(r'\b(and ors\.?|others|anr\.?|another)\b', '', n)
                n = re.sub(r'[^a-z0-9\s]', '', n)
                return ' '.join(n.split())
                
            unique_cases = {}
            for case in analysis["case_laws"]:
                case_name = str(case.get("case_name", ""))
                if not case_name: continue
                
                norm = normalize_name(case_name)
                
                # Check if we already have this case (exact normalized match)
                if norm in unique_cases:
                    existing = unique_cases[norm]
                    # Keep the one with more fields populated
                    existing_score = sum(1 for k, v in existing.items() if v and str(v).lower() not in ('', 'unknown', 'n/a', 'na'))
                    new_score = sum(1 for k, v in case.items() if v and str(v).lower() not in ('', 'unknown', 'n/a', 'na'))
                    if new_score > existing_score:
                        unique_cases[norm] = case
                else:
                    unique_cases[norm] = case
                    
            analysis["case_laws"] = list(unique_cases.values())
        
        save_to_vector_db(file_hash, file.filename, text, analysis, source="document")
        
        current_time = datetime.now()
        if (current_time - last_save_time).total_seconds() > SAVE_INTERVAL_SECONDS:
            background_tasks.add_task(background_save_data)
            last_save_time = current_time
        
        return JSONResponse({
            "status": "success",
            "filename": file.filename,
            "text_length": len(text),
            "analysis": analysis,
            "file_hash": file_hash
        })
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Analyze error: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

def fallback_external_search(query: str) -> list:
    results = []
    try:
        import os, requests
        from bs4 import BeautifulSoup
        IK_API_TOKEN = os.getenv('IK_API_TOKEN', '')
        logger.info(f"Fallback IK_API_TOKEN loaded? {'YES' if IK_API_TOKEN else 'NO'}")
        if not IK_API_TOKEN: return []
        
        headers = {'Authorization': 'Token ' + IK_API_TOKEN}
        params = {'formInput': query}
        r = requests.post('https://api.indiankanoon.org/search/', headers=headers, data=params, timeout=10)
        logger.info(f"Fallback IK response status: {r.status_code}")
        
        if r.status_code == 200:
            all_docs = r.json().get('docs', [])
            logger.info(f"Fallback IK docs found total: {len(all_docs)}")
            
            # Headline pre-ranking
            query_terms = set([t.lower() for t in query.split() if len(t) > 3])
            scored_docs = []
            for doc in all_docs:
                headline_text = doc.get('headline', '').replace('<b>', '').replace('</b>', '').lower()
                title_text = doc.get('title', '').replace('<b>', '').replace('</b>', '').lower()
                combined_text = headline_text + " " + title_text
                score = sum(1 for qt in query_terms if qt in combined_text)
                scored_docs.append((score, doc))
            
            scored_docs.sort(key=lambda x: x[0], reverse=True)
            docs = [doc for score, doc in scored_docs[:2]] # Take top 2 highest snippet match
            logger.info(f"Fallback IK selected docs: {len(docs)}")
            
            for doc in docs:
                title = doc.get('title', '').replace('<b>', '').replace('</b>', '')
                headline = doc.get('headline', '').replace('<b>', '').replace('</b>', '')
                
                full_text = headline
                tid = doc.get('tid')
                if tid:
                    try:
                        url = f'https://indiankanoon.org/doc/{tid}/'
                        doc_r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
                        if doc_r.status_code == 200:
                            soup = BeautifulSoup(doc_r.text, 'lxml')
                            for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'a']): 
                                tag.decompose()
                            clean_text = soup.get_text(separator=' ', strip=True)
                            
                            idx = clean_text.find('Translation')
                            if idx != -1:
                                clean_text = clean_text[idx + 11:]
                            elif clean_text.find('Premium') != -1:
                                clean_text = clean_text[clean_text.find('Premium') + 7:]
                            
                            # Semantic Chunking logic for Document Research
                            import textwrap
                            import numpy as np
                            chunks = textwrap.wrap(clean_text, width=1500, break_long_words=False, break_on_hyphens=False)
                            if chunks:
                                # Simple keyword matching to find most relevant chunks
                                query_terms = set([t.lower() for t in query.split() if len(t) > 3])
                                scored_chunks = []
                                for chunk in chunks:
                                    chunk_lower = chunk.lower()
                                    score = sum(1 for qt in query_terms if qt in chunk_lower)
                                    scored_chunks.append((score, chunk))
                                scored_chunks.sort(key=lambda x: x[0], reverse=True)
                                best_chunks = [c for s, c in scored_chunks[:2]] # Take top 2 chunks (up to 3000 chars total)
                                full_text = "... ".join(best_chunks)
                            else:
                                full_text = headline
                            
                            if len(full_text) < 50:
                                full_text = headline
                    except Exception as e:
                        logger.error(f'Failed to fetch doc {tid}: {e}')

                results.append({
                    'file_hash': 'external_' + str(tid),
                    'filename': title,
                    'text': full_text,
                    'snippet': full_text,
                    'analysis': {'summary': headline},
                    'confidence': 85.0,
                    'source': 'indian_kanoon',
                    'url': f"https://indiankanoon.org/doc/{tid}/"
                })
    except Exception as e:
        logger.error(f'External search failed: {e}')
    return results

@app.post("/api/search/query")
async def search_legal_query(query: str = Form(...)):
    evaluation_started = _eval_clock()
    try:
        logger.info(f"🔍 Query: {query}")
        
        if not is_law_related_query(query):
            return JSONResponse({
                "status": "success",
                "source": "mixed",
                "results": [],
                "query": query
            })
        
        from legal_sources import search as search_sources, load_source
        from agentic_ai.acquisition import document
        local_results = semantic_search(query)
        local_docs = [document([vector_metadata[row['file_hash']]['text']], row.get('filename','Local document'),
            'research_vector_db', url=row.get('url') or '') for row in local_results if row.get('file_hash') in vector_metadata]
        source_search_result = search_sources(query, local_docs=local_docs, purpose='reference documents')
        results = []
        if source_search_result['route'] == 'vector_db':
            results = local_results
        for row in ([] if results else source_search_result['results']):
            doc = load_source(row['id'])
            text = '\n\n'.join(doc['pages'])
            results.append({'file_hash':row['id'], 'filename':row['title'], 'text':text,
                'analysis':{'summary':text[:600]}, 'source':source_search_result['route'], 'url':row['url'],
                'source_id':row['id'], 'confidence':None})
        _eval_ids(results)
        _eval_record('research', {'id': f'search_{uuid.uuid4().hex}', 'user_input': query, 'retrieval_recorded':True,
            'retrieval_collection': _eval_collection(vector_metadata, 300) if source_search_result['route'] == 'vector_db' else None,
            'source_origin':source_search_result['route'], 'source_search':source_search_result,
            'retrieved_ids': [item['chunk_id'] for item in results], 'retrieved_items': results,
            'retrieved_contexts': [item.get('text') or item.get('snippet') or '' for item in results],
            'retrieval_latency_ms': (_eval_clock()-evaluation_started)*1000,
            'metadata': {'retrieval_config': {'index_type': 'IndexFlatL2', 'embedding_model': 'text-embedding-3-small', 'unit': 'document', 'external_fallback_possible': True}}})
        return JSONResponse({
            "status": "success",
            "source": source_search_result["route"] or "none",
            "source_search": source_search_result,
            "message":source_search_result["message"],
            "results": results,
            "query": query,
            "timestamp": datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Search error: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/documents")
async def get_documents():
    """Get list of all analyzed documents"""
    try:
        documents = []
        remarks = load_remarks()
        
        for file_hash, meta in sorted(vector_metadata.items(), 
                                      key=lambda x: x[1].get("timestamp", ""), reverse=True):
            documents.append({
                "id": file_hash,
                "file_hash": file_hash,
                "title": meta.get("filename", "Unknown"),
                "filename": meta.get("filename", "Unknown"),
                "analyzed_at": meta.get("timestamp", ""),
                "summary": meta.get("analysis", {}).get("summary", "No summary")[:200],
                "source": meta.get("source", "document"),
                "url": meta.get("url"),
                "remark": remarks.get(file_hash, {}).get("remark")
            })
        
        return JSONResponse({
            "success": True,
            "documents": documents,
            "total": len(documents)
        })
    except Exception as e:
        logger.error(f"Error fetching documents: {str(e)}", exc_info=True)
        return JSONResponse({
            "success": False,
            "error": str(e),
            "documents": []
        }, status_code=500)

@app.get("/api/history")
async def get_history():
    """Get search/analysis history - same as documents for now"""
    try:
        history = []
        remarks = load_remarks()
        
        for file_hash, meta in sorted(vector_metadata.items(), 
                                      key=lambda x: x[1].get("timestamp", ""), reverse=True):
            history.append({
                "file_hash": file_hash,
                "filename": meta.get("filename", "Unknown"),
                "timestamp": meta.get("timestamp", ""),
                "summary": meta.get("analysis", {}).get("summary", "No summary"),
                "source": meta.get("source", "document"),
                "url": meta.get("url"),
                "remark": remarks.get(file_hash, {}).get("remark")
            })
        
        return JSONResponse({
            "success": True,
            "history": history,
            "total": len(history)
        })
    except Exception as e:
        logger.error(f"History error: {str(e)}", exc_info=True)
        return JSONResponse({
            "success": False,
            "error": str(e),
            "history": []
        }, status_code=500)

@app.get("/api/document/{file_hash}")
async def get_document(file_hash: str):
    try:
        if file_hash not in vector_metadata:
            from legal_sources import load_source
            try:
                doc = load_source(file_hash)
            except ValueError:
                raise HTTPException(status_code=404, detail="Not found")
            text = '\n\n'.join(doc['pages'])
            return JSONResponse({'filename':doc['source']['filename'], 'text':text,
                'analysis':{'summary':text[:600]}, 'source':doc['source']['origin'], 'url':doc['source'].get('url'),
                'remark':load_remarks().get(file_hash, {}).get('remark')})
        remarks = load_remarks()
        return JSONResponse({
            "filename": vector_metadata[file_hash]["filename"],
            "text": vector_metadata[file_hash]["text"],
            "analysis": vector_metadata[file_hash]["analysis"],
            "timestamp": vector_metadata[file_hash]["timestamp"],
            "source": vector_metadata[file_hash].get("source", "document"),
            "url": vector_metadata[file_hash].get("url"),
            "remark": remarks.get(file_hash, {}).get("remark")
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/document/{file_hash}")
async def delete_document(file_hash: str):
    try:
        if file_hash not in vector_metadata:
            raise HTTPException(status_code=404, detail="Not found")
        
        del vector_metadata[file_hash]
        rebuild_vector_index()
        save_vector_metadata()
        save_faiss_index()
        
        remarks = load_remarks()
        if file_hash in remarks:
            del remarks[file_hash]
            save_remarks(remarks)
        
        return JSONResponse({"status": "success"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    print("\n🚀 Research Backend API Server")
    print("=" * 60)
    print(f"✅ Starting on http://0.0.0.0:8001")
    print("=" * 60 + "\n")
    uvicorn.run("backend:app", host="0.0.0.0", port=8001, reload=True)
