import os
import shutil
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from fastapi import FastAPI, UploadFile, File, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from app.models import UploadResponse, Chapter, BookMetadata
from app.services.pdf_service import PDFService
from app.services.llm_service import LLMService

app = FastAPI(
    title="Intelligent PDF-to-Audiobook API",
    description="Extracts chapters from PDFs, cleans text with Gemini LLM, and synthesizes neural audio.",
    version="2.0.0"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Robust storage directories resolution
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORAGE_DIR = os.path.join(BASE_DIR, "storage")
UPLOAD_DIR = os.path.join(STORAGE_DIR, "uploads")
AUDIO_DIR = os.path.join(STORAGE_DIR, "audio")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(AUDIO_DIR, exist_ok=True)

# Services
books_db: Dict[str, Dict[str, Any]] = {}
pdf_service = PDFService(storage_dir=STORAGE_DIR)
llm_service = LLMService()

class ApiKeyRequest(BaseModel):
    api_key: str

@app.get("/", response_class=HTMLResponse)
async def home_test_ui():
    """
    Interactive Visual Dashboard with Full LLM Capabilities.
    """
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Intelligent PDF-to-Audiobook</title>
        <script src="https://cdn.tailwindcss.com"></script>
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
            body { font-family: 'Plus Jakarta Sans', sans-serif; }
        </style>
    </head>
    <body class="bg-slate-950 text-slate-100 min-h-screen">
        <div class="max-w-6xl mx-auto px-4 py-8">
            <!-- Header -->
            <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-6 mb-8 gap-4">
                <div>
                    <h1 class="text-2xl font-bold bg-gradient-to-r from-indigo-400 via-purple-300 to-pink-400 bg-clip-text text-transparent">
                        🎧 Intelligent PDF-to-Audiobook
                    </h1>
                    <p class="text-slate-400 text-sm mt-1">AI-Powered Chapter Extraction & Narration Preprocessing</p>
                </div>
                <div class="flex items-center gap-3">
                    <button id="apiKeyBtn" onclick="openKeyModal()" class="px-3.5 py-1.5 text-xs font-semibold rounded-xl transition border flex items-center gap-1.5 bg-slate-900 border-slate-700 text-slate-300 hover:border-indigo-500">
                        <span id="keyStatusDot" class="w-2 h-2 rounded-full bg-amber-400"></span>
                        <span id="keyStatusText">Gemini API Key</span>
                    </button>
                    <a href="/docs" target="_blank" class="px-3 py-1.5 text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-xl transition border border-slate-700">
                        Swagger API ↗
                    </a>
                </div>
            </div>

            <!-- Upload Card -->
            <div class="bg-slate-900 border border-slate-800 rounded-2xl p-8 mb-8 shadow-xl">
                <div id="dropZone" class="border-2 border-dashed border-slate-700 hover:border-indigo-500 rounded-xl p-8 text-center cursor-pointer transition bg-slate-950/50">
                    <div class="text-4xl mb-3">📄</div>
                    <h3 class="text-lg font-semibold text-slate-200">Select or drop any PDF book here</h3>
                    <p class="text-slate-400 text-sm mt-1">Textbooks, novels, papers, or articles (up to 150MB)</p>
                    <input type="file" id="fileInput" accept=".pdf" class="hidden">
                    <button onclick="document.getElementById('fileInput').click()" class="mt-4 px-5 py-2.5 bg-indigo-600 hover:bg-indigo-500 font-medium text-sm rounded-xl transition shadow-lg shadow-indigo-600/30">
                        Choose PDF File
                    </button>
                </div>
                <div id="uploadStatus" class="mt-4 text-center text-sm font-medium hidden"></div>
            </div>

            <!-- Result Section -->
            <div id="resultSection" class="hidden grid grid-cols-1 md:grid-cols-3 gap-6">
                <!-- Book Info & Chapter Drawer -->
                <div class="md:col-span-1 bg-slate-900 border border-slate-800 rounded-2xl p-5 h-fit">
                    <div class="border-b border-slate-800 pb-4 mb-4">
                        <div class="flex items-center justify-between">
                            <span class="text-xs uppercase tracking-wider font-bold text-indigo-400">Book Details</span>
                            <button onclick="refineMetadata()" class="text-[11px] text-purple-400 hover:text-purple-300 underline font-medium">✨ AI Refine</button>
                        </div>
                        <h2 id="bookTitle" class="text-lg font-bold text-slate-100 mt-1"></h2>
                        <p id="bookAuthor" class="text-slate-400 text-xs mt-0.5"></p>
                        <div class="flex flex-wrap gap-2 mt-3 text-xs">
                            <span id="bookPages" class="bg-slate-800 px-2.5 py-1 rounded-md text-slate-300"></span>
                            <span id="bookChapters" class="bg-slate-800 px-2.5 py-1 rounded-md text-slate-300"></span>
                            <span id="bookGenre" class="hidden bg-purple-950/80 border border-purple-800/50 px-2.5 py-1 rounded-md text-purple-300"></span>
                        </div>
                    </div>

                    <h3 class="text-xs uppercase tracking-wider font-bold text-slate-400 mb-3">Sections & Chapters</h3>
                    <div id="chapterList" class="space-y-2 max-h-[500px] overflow-y-auto pr-1"></div>
                </div>

                <!-- Chapter Reader & LLM Toolbar -->
                <div class="md:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-6 flex flex-col justify-between">
                    <div>
                        <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-4 mb-4 gap-2">
                            <div>
                                <span class="text-xs uppercase tracking-wider font-bold text-purple-400">Active Section</span>
                                <h3 id="activeChapterTitle" class="text-xl font-bold text-slate-100 mt-1">Select a section</h3>
                                <div id="chapterStats" class="text-xs text-slate-400 mt-1"></div>
                            </div>
                            
                            <!-- LLM Action Buttons -->
                            <div class="flex items-center gap-2">
                                <button onclick="runScriptDoctor()" title="Cleans citations, resolves abbreviations, and formats for audio" class="px-3 py-1.5 bg-indigo-600/80 hover:bg-indigo-600 text-xs font-semibold rounded-lg transition border border-indigo-500/50 flex items-center gap-1.5 shadow-sm">
                                    <span>🩺</span> Script Doctor
                                </button>
                                <button onclick="runSummary()" title="2-minute executive summary and key takeaways" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-xs font-semibold rounded-lg transition border border-slate-700 flex items-center gap-1.5">
                                    <span>📋</span> Summary
                                </button>
                                <button onclick="runCasting()" title="Identifies characters and dialogues for story narration" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-xs font-semibold rounded-lg transition border border-slate-700 flex items-center gap-1.5">
                                    <span>🎭</span> Cast Story
                                </button>
                            </div>
                        </div>

                        <!-- Processing Indicator -->
                        <div id="llmIndicator" class="hidden mb-3 p-3 rounded-xl bg-indigo-950/50 border border-indigo-800 text-xs text-indigo-300 flex items-center justify-between">
                            <span id="llmIndicatorText">⏳ AI is processing...</span>
                        </div>

                        <!-- Summary Card (When Generated) -->
                        <div id="summaryCard" class="hidden mb-4 p-4 rounded-xl bg-slate-950 border border-purple-900/40 text-sm">
                            <div class="flex items-center justify-between mb-2">
                                <span class="text-xs font-bold text-purple-400 uppercase tracking-wider">🎯 Chapter Key Takeaways</span>
                                <button onclick="document.getElementById('summaryCard').classList.add('hidden')" class="text-xs text-slate-500 hover:text-slate-300">✕ Close</button>
                            </div>
                            <p id="summaryText" class="text-slate-300 text-xs leading-relaxed mb-3"></p>
                            <ul id="takeawaysList" class="space-y-1 text-xs text-slate-400 list-disc list-inside"></ul>
                        </div>

                        <!-- Text Area -->
                        <div class="relative">
                            <textarea id="chapterText" class="w-full h-[460px] bg-slate-950 border border-slate-800 rounded-xl p-4 text-slate-300 text-sm leading-relaxed focus:outline-none focus:border-indigo-500 resize-none font-mono"></textarea>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- API Key Modal -->
        <div id="keyModal" class="hidden fixed inset-0 bg-black/70 flex items-center justify-center p-4 z-50">
            <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6 max-w-md w-full shadow-2xl">
                <div class="flex justify-between items-center mb-4">
                    <h3 class="text-lg font-bold text-slate-100">🔑 Gemini Cloud API Key</h3>
                    <button onclick="closeKeyModal()" class="text-slate-400 hover:text-slate-200">✕</button>
                </div>
                <p class="text-xs text-slate-400 mb-4 leading-relaxed">
                    Google gives you <b>1,500 free requests per day</b> with no credit card required. Get your free key at 
                    <a href="https://aistudio.google.com/" target="_blank" class="text-indigo-400 underline">aistudio.google.com</a>.
                </p>
                <input type="password" id="keyInput" placeholder="Paste your AI Studio API key here" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-4 py-2.5 text-sm text-slate-200 focus:outline-none focus:border-indigo-500 mb-4">
                <div class="flex justify-end gap-2">
                    <button onclick="closeKeyModal()" class="px-4 py-2 text-xs font-semibold text-slate-400 hover:text-slate-200">Cancel</button>
                    <button onclick="saveApiKey()" class="px-5 py-2 bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white rounded-xl transition">Save Key</button>
                </div>
            </div>
        </div>

        <script>
            const fileInput = document.getElementById('fileInput');
            const dropZone = document.getElementById('dropZone');
            const uploadStatus = document.getElementById('uploadStatus');
            const resultSection = document.getElementById('resultSection');
            let currentBookData = null;
            let currentChapter = null;

            // Check LLM status on load
            fetch('/api/llm/status').then(r => r.json()).then(data => {
                updateKeyBadge(data.configured);
            });

            function updateKeyBadge(isConfigured) {
                const dot = document.getElementById('keyStatusDot');
                const text = document.getElementById('keyStatusText');
                if (isConfigured) {
                    dot.className = 'w-2 h-2 rounded-full bg-emerald-400';
                    text.innerText = 'Gemini AI Active';
                } else {
                    dot.className = 'w-2 h-2 rounded-full bg-amber-400';
                    text.innerText = 'Set Gemini API Key';
                }
            }

            function openKeyModal() { document.getElementById('keyModal').classList.remove('hidden'); }
            function closeKeyModal() { document.getElementById('keyModal').classList.add('hidden'); }

            async function saveApiKey() {
                const key = document.getElementById('keyInput').value.trim();
                if (!key) return;
                const res = await fetch('/api/settings/api-key', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ api_key: key })
                });
                const data = await res.json();
                updateKeyBadge(data.configured);
                closeKeyModal();
                alert(data.configured ? '✅ Gemini API Key connected successfully!' : 'Key saved.');
            }

            dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('border-indigo-500'); });
            dropZone.addEventListener('dragleave', () => { dropZone.classList.remove('border-indigo-500'); });
            dropZone.addEventListener('drop', (e) => {
                e.preventDefault();
                dropZone.classList.remove('border-indigo-500');
                if (e.dataTransfer.files.length > 0) handleFile(e.dataTransfer.files[0]);
            });
            fileInput.addEventListener('change', (e) => {
                if (e.target.files.length > 0) handleFile(e.target.files[0]);
            });

            async function handleFile(file) {
                if (!file.name.endsWith('.pdf')) {
                    alert('Please select a valid PDF file.');
                    return;
                }

                uploadStatus.classList.remove('hidden', 'text-emerald-400', 'text-red-400');
                uploadStatus.classList.add('text-indigo-400');
                uploadStatus.innerHTML = `⏳ Analyzing and extracting sections from <b>${file.name}</b>...`;

                const formData = new FormData();
                formData.append('file', file);

                try {
                    const res = await fetch('/api/upload', { method: 'POST', body: formData });
                    if (!res.ok) throw new Error('Upload failed with status ' + res.status);
                    const data = await res.json();
                    currentBookData = data;
                    renderBook(data);
                    uploadStatus.innerHTML = `✅ Successfully extracted <b>${data.book.total_chapters} chapters</b> (${data.chapters.length} sections) from ${data.book.title}!`;
                    uploadStatus.classList.add('text-emerald-400');
                } catch (err) {
                    uploadStatus.innerHTML = `❌ Error: ${err.message}`;
                    uploadStatus.classList.add('text-red-400');
                }
            }

            function renderBook(data) {
                resultSection.classList.remove('hidden');
                document.getElementById('bookTitle').innerText = data.book.title;
                document.getElementById('bookAuthor').innerText = data.book.author && data.book.author !== 'Unknown' ? `by ${data.book.author}` : '';
                document.getElementById('bookPages').innerText = `📄 ${data.book.total_pages} Pages`;
                document.getElementById('bookChapters').innerText = `📚 ${data.book.total_chapters} Chapters`;

                const list = document.getElementById('chapterList');
                list.innerHTML = '';
                data.chapters.forEach((ch, idx) => {
                    const item = document.createElement('button');
                    item.className = `w-full text-left p-3 rounded-xl transition border border-slate-800 hover:border-slate-700 bg-slate-950/60 hover:bg-slate-800 flex flex-col gap-1 ${idx === 0 ? 'border-indigo-500/50 bg-slate-800' : ''}`;
                    item.innerHTML = `
                        <span class="text-xs font-semibold text-indigo-400">${ch.title}</span>
                        <div class="flex justify-between items-center text-[11px] text-slate-400">
                            <span>p. ${ch.start_page}–${ch.end_page}</span>
                            <span>⏱️ ~${ch.estimated_listening_minutes} mins</span>
                        </div>
                    `;
                    item.onclick = () => selectChapter(ch, item);
                    list.appendChild(item);
                });

                if (data.chapters.length > 0) {
                    selectChapter(data.chapters[0], list.children[0]);
                }
            }

            function selectChapter(ch, element) {
                currentChapter = ch;
                document.querySelectorAll('#chapterList button').forEach(b => b.classList.remove('border-indigo-500/50', 'bg-slate-800'));
                if (element) element.classList.add('border-indigo-500/50', 'bg-slate-800');

                document.getElementById('activeChapterTitle').innerText = ch.title;
                document.getElementById('chapterStats').innerHTML = `
                    <span>Pages ${ch.start_page}–${ch.end_page} • ${ch.word_count.toLocaleString()} words • ⏱️ ~${ch.estimated_listening_minutes} mins</span>
                `;
                document.getElementById('chapterText').value = ch.text || ch.preview_text;
                document.getElementById('summaryCard').classList.add('hidden');
            }

            // LLM Feature 1: Refine Metadata
            async function refineMetadata() {
                if (!currentBookData) return;
                showIndicator('✨ Gemini is analyzing the cover and title page...');
                try {
                    const res = await fetch(`/api/books/${currentBookData.book.book_id}/refine-metadata`, { method: 'POST' });
                    const meta = await res.json();
                    document.getElementById('bookTitle').innerText = meta.title;
                    if (meta.author) document.getElementById('bookAuthor').innerText = `by ${meta.author}`;
                    if (meta.genre) {
                        const g = document.getElementById('bookGenre');
                        g.innerText = meta.genre;
                        g.classList.remove('hidden');
                    }
                    hideIndicator('✅ Metadata refined with Gemini!');
                } catch(e) {
                    hideIndicator('Failed to refine metadata.');
                }
            }

            // LLM Feature 2: Audio Script Doctor
            async function runScriptDoctor() {
                if (!currentChapter) return;
                showIndicator('🩺 Script Doctor is removing citations, fixing abbreviations & tuning for speech...');
                try {
                    const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/clean-script`, { method: 'POST' });
                    const data = await res.json();
                    document.getElementById('chapterText').value = data.clean_script;
                    hideIndicator(data.ai_enhanced ? '✅ Narration script perfected by Gemini!' : '✅ Cleaned with heuristic cleaner.');
                } catch (e) {
                    hideIndicator('Error running Script Doctor.');
                }
            }

            // LLM Feature 3: Summary & Takeaways
            async function runSummary() {
                if (!currentChapter) return;
                showIndicator('📋 Generating 2-minute executive summary & key takeaways...');
                try {
                    const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/summary`, { method: 'POST' });
                    const data = await res.json();
                    if (data.quick_summary) {
                        document.getElementById('summaryText').innerText = data.quick_summary;
                        const list = document.getElementById('takeawaysList');
                        list.innerHTML = '';
                        (data.key_takeaways || []).forEach(t => {
                            const li = document.createElement('li');
                            li.innerText = t;
                            list.appendChild(li);
                        });
                        document.getElementById('summaryCard').classList.remove('hidden');
                        hideIndicator('✅ Summary generated!');
                    }
                } catch (e) {
                    hideIndicator('Error generating summary.');
                }
            }

            // LLM Feature 4: Story Casting
            async function runCasting() {
                if (!currentChapter) return;
                showIndicator('🎭 Analyzing character dialogue turns and assigning roles...');
                try {
                    const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/cast-dialogue`, { method: 'POST' });
                    const data = await res.json();
                    const castInfo = (data.characters || []).map(c => `${c.name} (${c.gender})`).join(', ');
                    hideIndicator(`🎭 Cast identified: ${castInfo || 'Narrator only'}`);
                    alert(`Characters detected: ${castInfo || 'Narrator only'}\nTotal dialogue segments: ${(data.segments || []).length}`);
                } catch(e) {
                    hideIndicator('Error casting story dialogue.');
                }
            }

            function showIndicator(text) {
                const ind = document.getElementById('llmIndicator');
                document.getElementById('llmIndicatorText').innerText = text;
                ind.classList.remove('hidden');
            }

            function hideIndicator(msg) {
                const ind = document.getElementById('llmIndicator');
                document.getElementById('llmIndicatorText').innerText = msg;
                setTimeout(() => ind.classList.add('hidden'), 3500);
            }
        </script>
    </body>
    </html>
    """

@app.get("/api/llm/status")
async def get_llm_status():
    """Checks whether the Gemini API key is configured."""
    return {
        "configured": llm_service.is_configured(),
        "model": llm_service.model_name
    }

@app.post("/api/settings/api-key")
async def set_api_key(req: ApiKeyRequest):
    """Sets the Gemini API key dynamically and saves to .env file."""
    llm_service.set_api_key(req.api_key)
    try:
        env_path = os.path.join(BASE_DIR, "..", ".env")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(f"GEMINI_API_KEY={req.api_key}\n")
    except Exception as e:
        print(f"Failed to persist .env: {e}")

    return {
        "success": True,
        "configured": llm_service.is_configured()
    }

@app.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: UploadFile = File(...)):
    """Receives and parses PDF, segments into chapters and front matter."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a PDF")

    safe_filename = file.filename.replace(" ", "_")
    saved_path = os.path.join(UPLOAD_DIR, safe_filename)
    
    with open(saved_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        book_meta, chapters = pdf_service.extract_book(saved_path, file.filename)
        
        books_db[book_meta.book_id] = {
            "metadata": book_meta,
            "chapters": {ch.id: ch for ch in chapters},
            "file_path": saved_path
        }

        return UploadResponse(
            success=True,
            book=book_meta,
            chapters=chapters
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract PDF: {str(e)}")

@app.post("/api/books/{book_id}/refine-metadata")
async def refine_metadata(book_id: str):
    """Uses Gemini to identify the true Title, Subtitle, Author, and Genre from cover pages."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    book_entry = books_db[book_id]
    file_path = book_entry.get("file_path")
    
    # Extract text from first 3 pages
    cover_text = ""
    if file_path and os.path.exists(file_path):
        import pymupdf as fitz
        doc = fitz.open(file_path)
        cover_text = "\n\n".join([doc[p].get_text("text") for p in range(min(3, doc.page_count))])
        doc.close()

    result = llm_service.refine_book_metadata(
        cover_text,
        default_title=book_entry["metadata"].title,
        default_author=book_entry["metadata"].author
    )

    if result.get("title"):
        book_entry["metadata"].title = result["title"]
    if result.get("author") and result["author"] != "Unknown":
        book_entry["metadata"].author = result["author"]

    return result

@app.post("/api/books/{book_id}/chapters/{chapter_id}/clean-script")
async def clean_script(book_id: str, chapter_id: str):
    """Uses the Gemini 'Audio Script Doctor' to rewrite chapter into natural spoken narration."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    result = llm_service.clean_audio_script(chapter.text, chapter.title)
    return result

@app.post("/api/books/{book_id}/chapters/{chapter_id}/summary")
async def chapter_summary(book_id: str, chapter_id: str):
    """Generates a 2-minute executive summary and key takeaways for the chapter."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    result = llm_service.summarize_chapter(chapter.title, chapter.text)
    return result

@app.post("/api/books/{book_id}/chapters/{chapter_id}/cast-dialogue")
async def cast_dialogue(book_id: str, chapter_id: str):
    """Segments chapter into narrator description and character dialogue turns for Story Mode."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    result = llm_service.cast_dialogue_segments(chapter.text)
    return result

@app.get("/api/books/{book_id}")
async def get_book(book_id: str):
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    return {
        "book": books_db[book_id]["metadata"],
        "chapters": list(books_db[book_id]["chapters"].values())
    }

@app.get("/api/books/{book_id}/chapters/{chapter_id}")
async def get_chapter(book_id: str, chapter_id: str):
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return chapters[chapter_id]
