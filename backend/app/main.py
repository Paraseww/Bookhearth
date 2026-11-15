import os
import sys
import logging
import shutil
import re
from typing import Dict, Any, List, Optional

# Ensure Windows C++ runtime DLLs in docling_parse are discoverable
if sys.platform == "win32":
    for p in sys.path:
        dp = os.path.join(p, "docling_parse")
        if os.path.isdir(dp):
            try:
                os.add_dll_directory(dp)
            except Exception:
                pass
            os.environ["PATH"] = dp + os.pathsep + os.environ.get("PATH", "")

from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from app.models import (
    UploadResponse, Chapter, BookMetadata,
    RefineMetadataResponse, CleanScriptResponse,
    ChapterSummaryResponse, CastingResponse,
    ModelConfigResponse, UpdateModelConfigRequest,
    VerifyConnectionRequest, VerifyConnectionResponse,
    ApiKeyRequest, ProviderChangeRequest,
    ConnectAccountRequest, DisconnectAccountRequest,
    VoiceInfo, VoicesResponse, SynthesizeRequest, SynthesizeResponse,
    CharacterVoiceAssignment, CastMembersResponse,
    CinematicSynthesizeRequest, CinematicSynthesizeResponse,
    EnhancedLayoutResponse, BookStatusResponse
)
from app.services.pdf_service import PDFService
from app.services.llm_service import UniversalAIGateway, LLMService
from app.services.tts_service import TTSService, DEFAULT_VOICE, SUPPORTED_VOICES
from app.services.cinematic_service import CinematicService
from app.services.docling_service import DoclingService

logger = logging.getLogger("echo.api")

app = FastAPI(
    title="Intelligent PDF-to-Audiobook API",
    description="Universal AI Gateway with OpenMaus-style dynamic model routing, Neural Voice Synthesis, and Cinematic Full-Cast Audio.",
    version="3.5.0"
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Storage directories resolution
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORAGE_DIR = os.environ.get("ECHO_STORAGE_DIR") or os.path.join(BASE_DIR, "storage")
UPLOAD_DIR = os.path.join(STORAGE_DIR, "uploads")
AUDIO_DIR = os.path.join(STORAGE_DIR, "audio")
IMAGES_DIR = os.path.join(STORAGE_DIR, "images")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(AUDIO_DIR, exist_ok=True)
os.makedirs(IMAGES_DIR, exist_ok=True)

# Mount static image directory for reader illustrations
app.mount("/api/storage/images", StaticFiles(directory=IMAGES_DIR), name="extracted_images")

# In-memory store & services
books_db: Dict[str, Dict[str, Any]] = {}
pdf_service = PDFService(storage_dir=STORAGE_DIR)
llm_service = UniversalAIGateway()
tts_service = TTSService(audio_dir=AUDIO_DIR)
cinematic_service = CinematicService(tts_service=tts_service)
docling_service = DoclingService(storage_dir=STORAGE_DIR)


def get_or_rehydrate_book(book_id: str) -> Optional[Dict[str, Any]]:
    """Retrieves book from memory or automatically rehydrates it from storage uploads."""
    if book_id in books_db:
        return books_db[book_id]
    if os.path.exists(UPLOAD_DIR):
        for fname in os.listdir(UPLOAD_DIR):
            if fname.lower().endswith(".pdf"):
                fpath = os.path.join(UPLOAD_DIR, fname)
                try:
                    b_meta, b_chs = pdf_service.extract_book(fpath, fname)
                    entry = {
                        "metadata": b_meta,
                        "chapters": {ch.id: ch for ch in b_chs},
                        "file_path": fpath
                    }
                    books_db[b_meta.book_id] = entry
                    if b_meta.book_id == book_id:
                        return entry
                except Exception as e:
                    logger.debug(f"Rehydration skip for {fname}: {e}")
    return None


def stream_file_range(filepath: str, start: int, end: int, chunk_size: int = 64 * 1024):
    """Yields byte chunks for HTTP Range partial content streaming."""
    with open(filepath, "rb") as f:
        f.seek(start)
        remaining = (end - start) + 1
        while remaining > 0:
            read_size = min(chunk_size, remaining)
            data = f.read(read_size)
            if not data:
                break
            remaining -= len(data)
            yield data


@app.get("/legacy-ui", response_class=HTMLResponse)
async def home_test_ui():
    """Universal AI Gateway Dashboard with OpenMaus-Style Model and Provider Selection."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Universal AI Gateway | PDF-to-Audiobook</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
        body { font-family: 'Plus Jakarta Sans', sans-serif; }
    </style>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen">
    <div class="max-w-6xl mx-auto px-4 py-8 pb-32">
        <!-- Header -->
        <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-6 mb-8 gap-4">
            <div>
                <h1 class="text-2xl font-bold bg-gradient-to-r from-indigo-400 via-purple-300 to-pink-400 bg-clip-text text-transparent">
                    🎧 Universal AI Gateway
                </h1>
                <p class="text-slate-400 text-sm mt-1">Multi-Provider Intelligent Audio Scripting Engine (OpenMaus Architecture)</p>
            </div>
            <div class="flex items-center gap-3">
                <!-- Model Switcher Pill -->
                <button id="modelHubBtn" onclick="openModelModal()" class="px-3.5 py-1.5 text-xs font-semibold rounded-xl transition border flex items-center gap-2 bg-slate-900 border-slate-700 text-slate-200 hover:border-indigo-500 shadow-sm">
                    <span id="modelDot" class="w-2 h-2 rounded-full bg-emerald-400"></span>
                    <span id="modelBadgeText">Gemini 1.5 Flash</span>
                    <span class="text-[10px] text-slate-500 font-normal">▼</span>
                </button>
                <a href="/docs" target="_blank" class="px-3 py-1.5 text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-xl transition border border-slate-700">
                    OpenAPI Docs ↗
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
                        <button onclick="refineMetadata()" title="Pillar 1: Metadata Detective" class="text-[11px] text-purple-400 hover:text-purple-300 underline font-semibold flex items-center gap-1">
                            <span>✨ AI Detective</span>
                        </button>
                    </div>
                    <h2 id="bookTitle" class="text-lg font-bold text-slate-100 mt-1"></h2>
                    <p id="bookSubtitle" class="text-slate-400 text-xs italic mt-0.5 hidden"></p>
                    <p id="bookAuthor" class="text-slate-300 text-xs mt-0.5"></p>
                    <div class="flex flex-wrap gap-2 mt-3 text-xs">
                        <span id="bookPages" class="bg-slate-800 px-2.5 py-1 rounded-md text-slate-300"></span>
                        <span id="bookChapters" class="bg-slate-800 px-2.5 py-1 rounded-md text-slate-300"></span>
                        <span id="bookGenre" class="hidden bg-purple-950/80 border border-purple-800/50 px-2.5 py-1 rounded-md text-purple-300"></span>
                    </div>
                    <p id="bookDescription" class="text-xs text-slate-400 mt-2.5 leading-relaxed hidden bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80"></p>
                </div>

                <div class="flex items-center justify-between mb-3">
                    <h3 class="text-xs uppercase tracking-wider font-bold text-slate-400">Sections & Chapters</h3>
                    <span class="text-[11px] text-slate-500">Click 🎧 to listen</span>
                </div>
                <div id="chapterList" class="space-y-2 max-h-[500px] overflow-y-auto pr-1"></div>
            </div>

            <!-- Chapter Reader & Audio/LLM Toolbar -->
            <div class="md:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-6 flex flex-col justify-between">
                <div>
                    <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-4 mb-4 gap-2">
                        <div>
                            <span class="text-xs uppercase tracking-wider font-bold text-purple-400">Active Section</span>
                            <h3 id="activeChapterTitle" class="text-xl font-bold text-slate-100 mt-1">Select a section</h3>
                            <div id="chapterStats" class="text-xs text-slate-400 mt-1"></div>
                        </div>
                        
                        <!-- Audio Listening & Cognitive Pillars Toolbar -->
                        <div class="flex flex-wrap items-center gap-2">
                            <button onclick="playCurrentChapter()" id="btnListenActive" title="Listen to this chapter with single narrator voice" class="px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white rounded-lg transition border border-emerald-500/50 flex items-center gap-1.5 shadow-md shadow-emerald-600/30">
                                <span id="btnListenIcon">🎧</span> <span id="btnListenText">Listen</span>
                            </button>
                            <button onclick="playCinematicChapter()" id="btnCinematicActive" title="Listen with full-cast cinematic voices (characters voiced by distinct male and female voice actors)" class="px-3.5 py-1.5 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 text-xs font-semibold text-white rounded-lg transition border border-pink-500/50 flex items-center gap-1.5 shadow-md shadow-pink-600/30">
                                <span id="btnCinematicIcon">🎭</span> <span id="btnCinematicText">Full-Cast Drama</span>
                            </button>
                            <button onclick="runScriptDoctor()" title="Audio Script Doctor (strips citations, resolves abbreviations, conversational lists)" class="px-3 py-1.5 bg-indigo-600/90 hover:bg-indigo-600 text-xs font-semibold rounded-lg transition border border-indigo-500/50 flex items-center gap-1.5 shadow-sm">
                                <span>🩺</span> Script Doctor
                            </button>
                            <button onclick="runSummary()" title="Study Companion (executive summary & key takeaways)" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-xs font-semibold rounded-lg transition border border-slate-700 flex items-center gap-1.5">
                                <span>📋</span> Summary
                            </button>
                            <button onclick="runCasting()" title="Casting Director (identifies dialogue & character turns)" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-xs font-semibold rounded-lg transition border border-slate-700 flex items-center gap-1.5">
                                <span>🎭</span> Cast Story
                            </button>
                        </div>
                    </div>

                    <!-- Processing Indicator -->
                    <div id="llmIndicator" class="hidden mb-3 p-3 rounded-xl bg-indigo-950/60 border border-indigo-800/80 text-xs text-indigo-300 flex items-center justify-between">
                        <span id="llmIndicatorText">⏳ AI is processing...</span>
                    </div>

                    <!-- Study Companion Card -->
                    <div id="summaryCard" class="hidden mb-4 p-4 rounded-xl bg-slate-950 border border-purple-900/50 text-sm shadow-inner">
                        <div class="flex items-center justify-between mb-2">
                            <span class="text-xs font-bold text-purple-400 uppercase tracking-wider">🎯 Study Companion: Key Takeaways</span>
                            <button onclick="document.getElementById('summaryCard').classList.add('hidden')" class="text-xs text-slate-500 hover:text-slate-300">✕</button>
                        </div>
                        <p id="summaryText" class="text-slate-300 text-xs leading-relaxed mb-3"></p>
                        <ul id="takeawaysList" class="space-y-1.5 text-xs text-slate-400 list-disc list-inside mb-3"></ul>
                        <div id="discussionCard" class="pt-2 border-t border-purple-950/80 text-xs text-purple-300 italic"></div>
                    </div>

                    <!-- Casting Director Card (Chunk 5 Interactive Voice Studio) -->
                    <div id="castingCard" class="hidden mb-4 p-4 rounded-xl bg-slate-950 border border-pink-900/50 text-sm shadow-inner">
                        <div class="flex flex-wrap items-center justify-between mb-2 gap-2">
                            <div class="flex items-center gap-2">
                                <span class="text-xs font-bold text-pink-400 uppercase tracking-wider">🎭 Casting Director: Character Voice Studio</span>
                                <span id="castStatsBadge" class="text-[10px] px-2 py-0.5 rounded-full bg-pink-950/80 border border-pink-700/60 text-pink-300 font-medium"></span>
                            </div>
                            <div class="flex items-center gap-2">
                                <button type="button" onclick="playCinematicChapter()" class="px-3 py-1 bg-gradient-to-r from-pink-600 to-purple-600 hover:from-pink-500 hover:to-purple-500 text-white text-xs font-bold rounded-lg shadow-sm flex items-center gap-1 transition">
                                    <span>🎬</span> Play Full Cast
                                </button>
                                <button type="button" onclick="document.getElementById('castingCard').classList.add('hidden')" class="text-xs text-slate-500 hover:text-slate-300 p-1">✕</button>
                            </div>
                        </div>
                        <p class="text-xs text-slate-400 mb-2.5">Neural voices are automatically assigned by character gender. You can customize any actor below:</p>
                        <div id="castMembers" class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2.5 mb-3"></div>
                        <div class="text-[11px] font-bold text-slate-400 uppercase tracking-wider mb-1.5 flex items-center justify-between">
                            <span>Dialogue Script Turns Preview</span>
                            <span id="castTurnsBadge" class="text-[10px] text-indigo-400"></span>
                        </div>
                        <div id="dialogueBreakdown" class="max-h-48 overflow-y-auto space-y-1.5 text-xs pr-1"></div>
                    </div>

                    <!-- Text Mode Tabs -->
                    <div class="flex items-center gap-2 mb-2">
                        <button id="tabOriginal" onclick="switchViewTab('original')" class="px-3 py-1 text-xs rounded-lg font-semibold bg-indigo-600 text-white">Original Text</button>
                        <button id="tabClean" onclick="switchViewTab('clean')" class="px-3 py-1 text-xs rounded-lg font-semibold bg-slate-800 text-slate-400 hover:text-slate-200">Narration Script</button>
                        <span id="modelEngineBadge" class="ml-auto text-[11px] text-slate-500 font-mono"></span>
                    </div>

                    <!-- Text Area -->
                    <div class="relative">
                        <textarea id="chapterText" class="w-full h-[460px] bg-slate-950 border border-slate-800 rounded-xl p-4 text-slate-300 text-sm leading-relaxed focus:outline-none focus:border-indigo-500 resize-none font-mono"></textarea>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- Persistent Neural Audio Player Bar (Chunk 3) -->
    <div id="playerBar" class="fixed bottom-0 left-0 right-0 bg-[#0f1015]/95 backdrop-blur-md border-t border-[#27282d] p-3 px-4 sm:px-6 shadow-2xl z-40 transition-transform duration-300 translate-y-full">
        <audio id="audioElement" preload="metadata"></audio>
        <div class="max-w-6xl mx-auto flex flex-col md:flex-row items-center justify-between gap-3">
            <!-- Track & Voice Info -->
            <div class="flex items-center gap-3 w-full md:w-1/4 min-w-0">
                <div class="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-600 to-purple-600 flex items-center justify-center text-white shrink-0 shadow-md">
                    <span id="playerDiscIcon" class="text-base">🎧</span>
                </div>
                <div class="min-w-0 flex-1">
                    <h4 id="playerChapterTitle" class="text-xs font-bold text-slate-100 truncate">No Chapter Playing</h4>
                    <div class="flex items-center gap-1.5 text-[11px] text-slate-400 mt-0.5 truncate">
                        <span id="playerBookTitle" class="truncate">Select a chapter</span>
                        <span>•</span>
                        <span id="playerVoiceBadge" class="text-indigo-400 font-medium shrink-0">Christopher</span>
                    </div>
                </div>
            </div>

            <!-- Center Controls & Scrubber -->
            <div class="flex flex-col items-center gap-1 w-full md:w-1/2">
                <!-- Controls (Rewind 15s, Play/Pause, Forward 15s) -->
                <div class="flex items-center gap-3">
                    <button onclick="skipAudio(-15)" title="Skip backward 15 seconds" class="p-1.5 text-slate-400 hover:text-slate-200 transition text-xs flex items-center gap-0.5">
                        <span>⏪</span> <span class="text-[10px] font-mono">15s</span>
                    </button>
                    <button id="mainPlayBtn" onclick="togglePlayPause()" title="Play / Pause" class="w-9 h-9 rounded-full bg-indigo-600 hover:bg-indigo-500 text-white flex items-center justify-center shadow-lg shadow-indigo-600/40 transition">
                        <span id="mainPlayIcon" class="text-sm">▶</span>
                    </button>
                    <button onclick="skipAudio(15)" title="Skip forward 15 seconds" class="p-1.5 text-slate-400 hover:text-slate-200 transition text-xs flex items-center gap-0.5">
                        <span class="text-[10px] font-mono">15s</span> <span>⏩</span>
                    </button>
                </div>

                <!-- Scrubber line -->
                <div class="flex items-center gap-2 w-full text-[11px] font-mono text-slate-400">
                    <span id="currentTimeDisplay" class="w-10 text-right">00:00</span>
                    <input type="range" id="seekScrubber" min="0" max="100" value="0" step="0.1" class="w-full h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-indigo-500 hover:accent-indigo-400 transition" oninput="onScrubInput()" onchange="onScrubChange()">
                    <span id="durationDisplay" class="w-10">00:00</span>
                </div>
            </div>

            <!-- Right: Voice Dropdown, Speed Pill, Volume -->
            <div class="flex items-center justify-end gap-2 w-full md:w-1/4">
                <!-- Voice Selector Dropdown -->
                <select id="voiceSelect" onchange="onVoiceChange()" class="bg-[#1c1d23] border border-[#2e3038] text-slate-300 text-xs rounded-xl px-2.5 py-1.5 focus:outline-none focus:border-indigo-500 font-medium cursor-pointer">
                    <option value="en-US-ChristopherNeural">🎙️ Christopher (US)</option>
                    <option value="en-US-JennyNeural">🎙️ Jenny (US)</option>
                    <option value="en-US-GuyNeural">🎙️ Guy (US)</option>
                    <option value="en-GB-RyanNeural">🎙️ Ryan (UK)</option>
                    <option value="en-GB-SoniaNeural">🎙️ Sonia (UK)</option>
                </select>

                <!-- Speed Button (Cycles 0.75x -> 1.0x -> 1.25x -> 1.5x -> 2.0x) -->
                <button id="speedBtn" onclick="cycleSpeed()" title="Playback speed" class="px-2.5 py-1.5 bg-[#1c1d23] border border-[#2e3038] hover:border-indigo-500 text-slate-300 hover:text-white text-xs font-mono font-semibold rounded-xl transition">
                    1.0x
                </button>

                <!-- Audio Volume / Mute -->
                <button id="muteBtn" onclick="toggleMute()" title="Mute / Unmute" class="p-1.5 text-slate-400 hover:text-slate-200 transition text-xs">
                    🔊
                </button>

                <!-- Download Audio Link -->
                <a id="downloadAudioLink" href="#" download="" title="Download MP3" class="hidden p-1.5 text-slate-400 hover:text-slate-200 transition text-xs">
                    ⬇️
                </a>
            </div>
        </div>
    </div>


    <!-- OpenMaus-Style Universal Model & Provider Modal -->
    <div id="modelModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 z-50">
        <div class="bg-[#121316] border border-[#27282d] rounded-2xl max-w-4xl w-full shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <!-- Modal Header -->
            <div class="p-5 border-b border-[#27282d] flex justify-between items-center bg-[#16171b]">
                <div>
                    <div class="flex items-center gap-2">
                        <span class="text-xs font-semibold text-slate-400 uppercase tracking-wider">AI /</span>
                        <h3 class="text-base font-bold text-slate-100 flex items-center gap-2">
                            <span>⚡</span> Model providers
                        </h3>
                    </div>
                    <p class="text-xs text-slate-400 mt-0.5">Manage frontier models and API credentials for audio scripting, summaries, and casting</p>
                </div>
                <button onclick="closeModelModal()" class="text-slate-400 hover:text-slate-200 p-1.5 rounded-lg hover:bg-slate-800 transition">✕</button>
            </div>

            <!-- Provider Cards Grid (OpenMaus Interface) -->
            <div class="p-6 overflow-y-auto max-h-[calc(90vh-130px)]">
                <div id="providerCardsGrid" class="grid grid-cols-1 md:grid-cols-2 gap-4"></div>
            </div>

            <!-- Modal Footer -->
            <div class="p-4 border-t border-[#27282d] bg-[#16171b] flex justify-between items-center text-xs text-slate-400">
                <span id="modalActiveStatusText">Active Engine: Loading...</span>
                <button onclick="closeModelModal()" class="px-4 py-2 font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 rounded-xl transition">
                    Done
                </button>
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
        let activeViewMode = 'original';
        let serverConfig = null;
        let expandedProviderId = null;

        // Vector Icons matching OpenMausBot Provider Palette
        const PROVIDER_ICONS = {
            gemini: `<svg class="w-5 h-5 text-indigo-400" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2L14.4 9.6L22 12L14.4 14.4L12 22L9.6 14.4L2 12L9.6 9.6L12 2Z"/></svg>`,
            anthropic: `<svg class="w-5 h-5 text-amber-500" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2L13.5 8H10.5L12 2ZM4.9 4.9L9.5 8.5L8.5 7.1L4.9 4.9ZM19.1 4.9L15.5 7.1L14.5 8.5L19.1 4.9ZM2 12L8 10.5V13.5L2 12ZM22 12L16 13.5V10.5L22 12ZM4.9 19.1L8.5 15.5L7.1 14.5L4.9 19.1ZM19.1 19.1L14.5 14.5L15.5 15.5L19.1 19.1ZM12 22L10.5 16H13.5L12 22Z"/></svg>`,
            openai: `<svg class="w-5 h-5 text-emerald-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>`,
            groq: `<svg class="w-5 h-5 text-orange-400" viewBox="0 0 24 24" fill="currentColor"><path d="M13 2L3 14h7v8l10-12h-7l0-8z"/></svg>`,
            deepseek: `<svg class="w-5 h-5 text-sky-400" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3C6.48 3 2 6.48 2 12c0 3.32 1.62 6.27 4.14 8.08L5 22l3.41-1.14C9.72 21.05 10.84 21.2 12 21.2c5.52 0 10-3.48 10-8.2S17.52 3 12 3z"/></svg>`,
            mistral: `<svg class="w-5 h-5 text-amber-500" viewBox="0 0 24 24" fill="currentColor"><rect x="3" y="4" width="4" height="16"/><rect x="17" y="4" width="4" height="16"/><rect x="10" y="9" width="4" height="11"/><rect x="7" y="6" width="3" height="4"/><rect x="14" y="6" width="3" height="4"/></svg>`,
            openrouter: `<svg class="w-5 h-5 text-purple-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><circle cx="5" cy="6" r="2.5"/><circle cx="19" cy="6" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="M7.5 7.5L9.5 10.5M16.5 7.5L14.5 10.5M7.5 16.5L9.5 13.5M16.5 16.5L14.5 13.5"/></svg>`,
            xai: `<svg class="w-5 h-5 text-slate-100" viewBox="0 0 24 24" fill="currentColor"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>`,
            cerebras: `<svg class="w-5 h-5 text-red-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="4" width="16" height="16" rx="2"/><circle cx="9" cy="9" r="1.5" fill="currentColor"/><circle cx="15" cy="9" r="1.5" fill="currentColor"/><circle cx="9" cy="15" r="1.5" fill="currentColor"/><circle cx="15" cy="15" r="1.5" fill="currentColor"/></svg>`,
            moonshot: `<svg class="w-5 h-5 text-indigo-300" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.389 5.389 0 0 1-4.4 2.26 5.403 5.403 0 0 1-5.4-5.4c0-1.81.89-3.42 2.26-4.4-.44-.06-.9-.1-1.36-.1z"/></svg>`,
            "openai-compat": `<svg class="w-5 h-5 text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8 12h8"/><path d="M12 8v8"/></svg>`
        };

        // Load config on startup
        refreshModelConfig();

        async function refreshModelConfig() {
            try {
                const res = await fetch('/api/llm/status');
                serverConfig = await res.json();
                if (!expandedProviderId) {
                    expandedProviderId = serverConfig.active_provider;
                }
                updateHeaderBadge(serverConfig);
            } catch (e) {
                console.error("Config fetch failed:", e);
            }
        }

        function updateHeaderBadge(cfg) {
            const dot = document.getElementById('modelDot');
            const badge = document.getElementById('modelBadgeText');
            const provObj = (cfg.providers || []).find(p => p.id === cfg.active_provider);
            const provName = provObj ? provObj.name : cfg.active_provider;
            
            badge.innerText = `${provName}: ${cfg.active_model}`;

            if (cfg.configured) {
                dot.className = 'w-2 h-2 rounded-full bg-emerald-400';
            } else {
                dot.className = 'w-2 h-2 rounded-full bg-amber-400';
            }

            const statusText = document.getElementById('modalActiveStatusText');
            if (statusText) {
                statusText.innerHTML = `Active Engine: <b class="text-indigo-400">${provName}</b> (${cfg.active_model}) · ${cfg.configured ? '<span class="text-emerald-400">Connected</span>' : '<span class="text-amber-400">Key required</span>'}`;
            }
        }

        function openModelModal() {
            if (!serverConfig) return;
            renderProviderCards();
            document.getElementById('modelModal').classList.remove('hidden');
        }

        function closeModelModal() {
            document.getElementById('modelModal').classList.add('hidden');
        }

        function toggleProviderDrawer(providerId) {
            expandedProviderId = (expandedProviderId === providerId) ? null : providerId;
            renderProviderCards();
        }

        function setModelInput(providerId, modelName) {
            const inp = document.getElementById(`input-model-${providerId}`);
            if (inp) {
                inp.value = modelName;
            }
        }

        function toggleCardKeyVisibility(providerId) {
            const inp = document.getElementById(`input-key-${providerId}`);
            if (inp) {
                inp.type = inp.type === 'password' ? 'text' : 'password';
            }
        }

        function renderProviderCards() {
            const grid = document.getElementById('providerCardsGrid');
            if (!grid || !serverConfig) return;
            grid.innerHTML = '';

            serverConfig.providers.forEach(p => {
                const isActive = p.id === serverConfig.active_provider;
                const isExpanded = p.id === expandedProviderId;
                const iconSvg = PROVIDER_ICONS[p.id] || PROVIDER_ICONS['openai-compat'];

                // Status label matching OpenMaus screenshot
                let statusBadgeHtml = '';
                let actionTriggerText = '';

                if (p.configured) {
                    statusBadgeHtml = `<span class="inline-flex items-center gap-1.5 text-xs text-emerald-400 font-medium"><span class="w-2 h-2 rounded-full bg-emerald-400 shadow-sm shadow-emerald-400/50"></span> Connected</span>`;
                    actionTriggerText = isActive ? `<span class="text-xs font-semibold text-indigo-400">Active ✓</span>` : `<span class="text-xs font-semibold text-slate-300 hover:text-white">Configure ↗</span>`;
                } else if (p.id === 'anthropic' || p.id === 'gemini') {
                    statusBadgeHtml = `<span class="inline-flex items-center gap-1.5 text-xs text-amber-400 font-medium"><span class="w-2 h-2 rounded-full bg-amber-400"></span> Sign-in required</span>`;
                    actionTriggerText = `<span class="text-xs font-semibold text-slate-300 hover:text-white">Sign in</span>`;
                } else {
                    statusBadgeHtml = `<span class="inline-flex items-center gap-1.5 text-xs text-amber-400 font-medium"><span class="w-2 h-2 rounded-full bg-amber-400"></span> Needs setup</span>`;
                    actionTriggerText = `<span class="text-xs font-semibold text-indigo-400 hover:text-indigo-300">Set up ↗</span>`;
                }

                const card = document.createElement('div');
                card.id = `card-${p.id}`;
                card.className = `rounded-2xl border transition-all duration-200 bg-[#18191e] ${isActive ? 'border-indigo-500/80 shadow-lg shadow-indigo-950/40 ring-1 ring-indigo-500/30' : 'border-[#27282d] hover:border-[#383a42]'}`;

                card.innerHTML = `
                    <!-- Card Top Header (Click to toggle drawer) -->
                    <div onclick="toggleProviderDrawer('${p.id}')" class="p-4 cursor-pointer select-none">
                        <div class="flex items-start justify-between">
                            <div class="flex items-center gap-3">
                                <div class="w-10 h-10 rounded-xl bg-[#202127] border border-[#2e3038] flex items-center justify-center shrink-0 shadow-inner">
                                    ${iconSvg}
                                </div>
                                <div>
                                    <h4 class="text-sm font-bold text-slate-100 flex items-center gap-2">
                                        ${p.name}
                                        ${isActive ? '<span class="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/40">Active</span>' : ''}
                                    </h4>
                                    <p class="text-xs text-slate-400 mt-0.5">${p.vendor}</p>
                                </div>
                            </div>
                            <div class="text-slate-400 hover:text-slate-200 p-1 transition-transform duration-200 ${isExpanded ? 'rotate-180' : ''}">
                                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
                            </div>
                        </div>

                        <!-- Card Status Row -->
                        <div class="flex items-center justify-between mt-4 pt-3 border-t border-[#25262c]">
                            <div>${statusBadgeHtml}</div>
                            <div>${actionTriggerText}</div>
                        </div>
                    </div>

                    <!-- Expandable OpenMaus Setup Drawer -->
                    <div id="drawer-${p.id}" class="${isExpanded ? '' : 'hidden'} px-4 pb-4 border-t border-[#25262c] pt-4 space-y-3.5 bg-[#141519]/70 rounded-b-2xl">
                        <!-- Direct Console / Sign-in Link -->
                        <a href="${p.auth_url}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between p-2.5 rounded-xl bg-[#1c1d23] border border-[#2e3038] hover:border-indigo-500/70 text-xs text-slate-300 hover:text-white transition group">
                            <span class="flex items-center gap-2">
                                <span>🔑</span>
                                <span>Sign in or get keys on <b>${p.vendor} Console</b></span>
                            </span>
                            <span class="text-indigo-400 group-hover:translate-x-0.5 transition font-semibold">Open ↗</span>
                        </a>

                        <!-- API Key Input -->
                        <div>
                            <div class="flex items-center justify-between mb-1">
                                <label class="text-[11px] font-bold text-slate-400 uppercase tracking-wider">API Key</label>
                                ${p.configured ? '<span class="text-[10px] text-emerald-400 font-medium">● Key configured</span>' : ''}
                            </div>
                            <div class="relative">
                                <input type="password" id="input-key-${p.id}" placeholder="${p.configured ? '●●●●●●●● (Saved - enter new to change)' : 'Paste API Key (' + p.env_var + ')'}" class="w-full bg-[#1c1d23] border border-[#2e3038] rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 font-mono pr-9">
                                <button type="button" onclick="toggleCardKeyVisibility('${p.id}')" class="absolute right-2.5 top-2 text-xs text-slate-400 hover:text-slate-200">👁️</button>
                            </div>
                        </div>

                        <!-- Model Selection -->
                        <div>
                            <label class="text-[11px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Model Selection</label>
                            <div class="flex flex-wrap gap-1.5 mb-2">
                                ${(p.popular_models || []).map(m => `
                                    <button type="button" onclick="setModelInput('${p.id}', '${m}')" class="text-[11px] px-2 py-0.5 rounded-lg bg-[#202127] border border-[#2e3038] text-slate-300 hover:border-indigo-500 hover:text-indigo-300 transition font-mono">
                                        ${m}
                                    </button>
                                `).join('')}
                            </div>
                            <input type="text" id="input-model-${p.id}" value="${isActive ? serverConfig.active_model : p.default_model}" placeholder="${p.default_model}" class="w-full bg-[#1c1d23] border border-[#2e3038] rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 font-mono">
                        </div>

                        <!-- Base URL -->
                        <div>
                            <label class="text-[11px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Base URL</label>
                            <input type="text" id="input-base-${p.id}" value="${p.default_base_url}" placeholder="${p.default_base_url}" class="w-full bg-[#1c1d23] border border-[#2e3038] rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 font-mono">
                        </div>

                        <!-- Action Buttons & Verification Status -->
                        <div class="pt-2 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2">
                            <button type="button" onclick="verifyCardConnection('${p.id}')" class="px-3 py-1.5 bg-[#202127] hover:bg-[#2b2d35] text-xs font-semibold rounded-xl border border-[#2e3038] text-slate-200 flex items-center justify-center gap-1.5 transition">
                                <span>⚡</span> Test Connection
                            </button>
                            <button type="button" onclick="saveCardProvider('${p.id}')" class="px-4 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white rounded-xl shadow-md shadow-indigo-600/30 transition flex items-center justify-center gap-1">
                                <span>Connect & Set Active</span>
                            </button>
                        </div>
                        <div id="verify-status-${p.id}" class="text-xs font-medium text-slate-400 min-h-[16px]"></div>
                    </div>
                `;

                grid.appendChild(card);
            });
        }

        async function verifyCardConnection(providerId) {
            const statusLabel = document.getElementById(`verify-status-${providerId}`);
            if (statusLabel) {
                statusLabel.className = 'text-xs font-medium text-indigo-400';
                statusLabel.innerText = '⚡ Testing endpoint connection...';
            }

            const modelVal = document.getElementById(`input-model-${providerId}`)?.value.trim();
            const keyVal = document.getElementById(`input-key-${providerId}`)?.value.trim();
            const baseVal = document.getElementById(`input-base-${providerId}`)?.value.trim();

            const payload = {
                provider: providerId,
                model: modelVal || undefined,
                api_key: keyVal || undefined,
                base_url: baseVal || undefined
            };

            try {
                const res = await fetch('/api/settings/verify', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (statusLabel) {
                    if (data.success) {
                        statusLabel.className = 'text-xs font-semibold text-emerald-400';
                        statusLabel.innerText = `✅ Connected (${data.latency_ms}ms)`;
                    } else {
                        statusLabel.className = 'text-xs font-medium text-red-400';
                        statusLabel.innerText = `❌ ${data.message}`;
                    }
                }
            } catch (e) {
                if (statusLabel) {
                    statusLabel.className = 'text-xs font-medium text-red-400';
                    statusLabel.innerText = `❌ Error: ${e.message}`;
                }
            }
        }

        async function saveCardProvider(providerId) {
            const modelVal = document.getElementById(`input-model-${providerId}`)?.value.trim();
            const keyVal = document.getElementById(`input-key-${providerId}`)?.value.trim();
            const baseVal = document.getElementById(`input-base-${providerId}`)?.value.trim();

            const payload = {
                provider: providerId,
                model: modelVal || undefined,
                api_key: keyVal || undefined,
                base_url: baseVal || undefined
            };

            try {
                const res = await fetch('/api/settings/model', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const updated = await res.json();
                serverConfig = updated;
                updateHeaderBadge(updated);
                renderProviderCards();
                showIndicator(`✅ AI Engine updated to ${updated.active_provider} (${updated.active_model})`);
            } catch (e) {
                alert(`Failed to save settings: ${e.message}`);
            }
        }

        // PDF Drag and Drop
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
                const item = document.createElement('div');
                item.className = `w-full text-left p-3 rounded-xl transition border border-slate-800 hover:border-slate-700 bg-slate-950/60 hover:bg-slate-800 flex items-center justify-between gap-2 group cursor-pointer ${idx === 0 ? 'border-indigo-500/50 bg-slate-800' : ''}`;
                item.id = `chapter-row-${ch.id}`;
                item.onclick = (e) => {
                    if (!e.target.closest('.listen-btn-trigger')) {
                        selectChapter(ch, item);
                    }
                };
                item.innerHTML = `
                    <div class="min-w-0 flex-1">
                        <span class="text-xs font-semibold text-indigo-400 truncate block">${ch.title}</span>
                        <div class="flex justify-between items-center text-[11px] text-slate-400 mt-1">
                            <span>p. ${ch.start_page}–${ch.end_page}</span>
                            <span>⏱️ ~${ch.estimated_listening_minutes} mins</span>
                        </div>
                    </div>
                    <button type="button" onclick="playChapterById('${ch.id}', event)" title="Listen to this section" class="listen-btn-trigger shrink-0 px-2.5 py-1.5 rounded-lg bg-[#1c1d23] hover:bg-emerald-600 text-slate-300 hover:text-white text-xs border border-[#2e3038] hover:border-emerald-500 transition shadow-sm flex items-center gap-1">
                        <span id="ch-listen-icon-${ch.id}">🎧</span>
                        <span class="text-[10px] font-semibold hidden sm:inline">Play</span>
                    </button>
                `;
                list.appendChild(item);
            });

            if (data.chapters.length > 0) {
                selectChapter(data.chapters[0], list.children[0]);
            }
        }

        function selectChapter(ch, element) {
            currentChapter = ch;
            document.querySelectorAll('#chapterList > div').forEach(b => b.classList.remove('border-indigo-500/50', 'bg-slate-800'));
            const targetEl = element || document.getElementById(`chapter-row-${ch.id}`);
            if (targetEl) targetEl.classList.add('border-indigo-500/50', 'bg-slate-800');

            document.getElementById('activeChapterTitle').innerText = ch.title;
            document.getElementById('chapterStats').innerHTML = `
                <span>Pages ${ch.start_page}–${ch.end_page} • ${ch.word_count.toLocaleString()} words • ⏱️ ~${ch.estimated_listening_minutes} mins</span>
            `;
            
            switchViewTab('original');
            document.getElementById('summaryCard').classList.add('hidden');
            document.getElementById('castingCard').classList.add('hidden');

            // Sync listen button state in header
            const btnText = document.getElementById('btnListenText');
            const btnIcon = document.getElementById('btnListenIcon');
            if (currentAudioChapterId === ch.id && audioElement && !audioElement.paused) {
                if (btnText) btnText.innerText = 'Pause';
                if (btnIcon) btnIcon.innerText = '⏸';
            } else {
                if (btnText) btnText.innerText = 'Listen';
                if (btnIcon) btnIcon.innerText = '🎧';
            }
        }

        function switchViewTab(mode) {
            activeViewMode = mode;
            const tabOrig = document.getElementById('tabOriginal');
            const tabClean = document.getElementById('tabClean');
            const badge = document.getElementById('modelEngineBadge');
            const ta = document.getElementById('chapterText');

            if (!currentChapter) return;

            if (mode === 'original') {
                tabOrig.className = 'px-3 py-1 text-xs rounded-lg font-semibold bg-indigo-600 text-white';
                tabClean.className = 'px-3 py-1 text-xs rounded-lg font-semibold bg-slate-800 text-slate-400 hover:text-slate-200';
                ta.value = currentChapter.text || currentChapter.preview_text;
                badge.innerText = `${currentChapter.word_count.toLocaleString()} words (raw print)`;
            } else {
                tabClean.className = 'px-3 py-1 text-xs rounded-lg font-semibold bg-indigo-600 text-white';
                tabOrig.className = 'px-3 py-1 text-xs rounded-lg font-semibold bg-slate-800 text-slate-400 hover:text-slate-200';
                const text = currentChapter.clean_script || currentChapter.text;
                ta.value = text;
                const words = text ? text.split(/\\s+/).filter(Boolean).length : 0;
                badge.innerText = `${words.toLocaleString()} words (spoken script)`;
            }
        }

        // Pillar 1: Metadata Detective
        async function refineMetadata() {
            if (!currentBookData) return;
            showIndicator(`✨ Metadata Detective: Analyzing cover pages via ${serverConfig.active_model}...`);
            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/refine-metadata`, { method: 'POST' });
                const meta = await res.json();
                if (meta.error) {
                    hideIndicator(`⚠️ ${meta.error}`);
                    openModelModal();
                    return;
                }
                document.getElementById('bookTitle').innerText = meta.title;
                if (meta.subtitle) {
                    const s = document.getElementById('bookSubtitle');
                    s.innerText = meta.subtitle;
                    s.classList.remove('hidden');
                }
                if (meta.author && meta.author !== 'Unknown') {
                    document.getElementById('bookAuthor').innerText = `by ${meta.author}`;
                }
                if (meta.genre) {
                    const g = document.getElementById('bookGenre');
                    g.innerText = meta.genre;
                    g.classList.remove('hidden');
                }
                if (meta.one_sentence_description) {
                    const d = document.getElementById('bookDescription');
                    d.innerText = `💡 ${meta.one_sentence_description}`;
                    d.classList.remove('hidden');
                }
                hideIndicator(`✅ Metadata refined by ${meta.provider} (${meta.model})!`);
            } catch(e) {
                hideIndicator('Failed to refine metadata.');
            }
        }

        // Pillar 2: Audio Script Doctor
        async function runScriptDoctor() {
            if (!currentChapter) return;
            showIndicator(`🩺 Script Doctor: Rewriting print text via ${serverConfig.active_model}...`);
            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/clean-script`, { method: 'POST' });
                const data = await res.json();
                if (data.error) {
                    hideIndicator(`⚠️ ${data.error}`);
                    openModelModal();
                    return;
                }
                currentChapter.clean_script = data.clean_script;
                switchViewTab('clean');
                hideIndicator(`✅ Narration script perfected by ${data.provider} (${data.model})!`);
            } catch (e) {
                hideIndicator('Error running Audio Script Doctor.');
            }
        }

        // Pillar 4: Study Companion
        async function runSummary() {
            if (!currentChapter) return;
            showIndicator(`📋 Study Companion: Generating executive summary via ${serverConfig.active_model}...`);
            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/summary`, { method: 'POST' });
                const data = await res.json();
                if (data.error) {
                    hideIndicator(`⚠️ ${data.error}`);
                    openModelModal();
                    return;
                }
                if (data.quick_summary) {
                    document.getElementById('summaryText').innerText = data.quick_summary;
                    const list = document.getElementById('takeawaysList');
                    list.innerHTML = '';
                    (data.key_takeaways || []).forEach(t => {
                        const li = document.createElement('li');
                        li.innerText = t;
                        list.appendChild(li);
                    });
                    if (data.discussion_question) {
                        document.getElementById('discussionCard').innerText = `💡 Comprehension Reflection: ${data.discussion_question}`;
                    }
                    document.getElementById('summaryCard').classList.remove('hidden');
                    hideIndicator(`✅ Summary synthesized by ${data.provider} (${data.model})!`);
                }
            } catch (e) {
                hideIndicator('Error generating study summary.');
            }
        }

        let customVoiceOverrides = {};

        function updateCharVoice(charName, voiceId) {
            customVoiceOverrides[charName] = voiceId;
            showIndicator(`🎙️ Assigned ${charName} to ${voiceId.split('-')[2] || voiceId}`);
        }

        // Pillar 3: Casting Director (Chunk 5 Interactive Voice Studio)
        async function runCasting() {
            if (!currentChapter) return;
            showIndicator(`🎭 Casting Director: Tagging character dialogues via ${serverConfig.active_model}...`);
            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/cast-dialogue`, { method: 'POST' });
                const data = await res.json();
                if (data.error) {
                    hideIndicator(`⚠️ ${data.error}`);
                    openModelModal();
                    return;
                }

                // Fetch automated voice casting recommendations
                const assignRes = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/cast-assignment?narrator_voice=${selectedVoice}`);
                const assignData = await assignRes.json();
                const availableVoices = assignData.available_voices || [];
                const assignedChars = assignData.characters || [];

                document.getElementById('castStatsBadge').innerText = `${assignedChars.length} characters detected`;
                document.getElementById('castTurnsBadge').innerText = `${data.segments.length} dialogue turns`;

                const membersDiv = document.getElementById('castMembers');
                membersDiv.innerHTML = '';

                assignedChars.forEach(c => {
                    const card = document.createElement('div');
                    card.className = 'p-2.5 rounded-xl bg-[#1c1d23] border border-[#2e3038] flex flex-col gap-1.5 shadow-sm';

                    let optionsHtml = '';
                    availableVoices.forEach(v => {
                        const isSel = (customVoiceOverrides[c.character_name] || c.voice_id) === v.id;
                        optionsHtml += `<option value="${v.id}" ${isSel ? 'selected' : ''}>${v.name}</option>`;
                    });

                    card.innerHTML = `
                        <div class="flex items-center justify-between">
                            <span class="text-xs font-bold text-slate-100 truncate">${c.character_name}</span>
                            <span class="text-[10px] px-1.5 py-0.5 rounded-md font-semibold ${c.gender === 'female' ? 'bg-pink-950/80 text-pink-300 border border-pink-700/60' : c.gender === 'male' ? 'bg-blue-950/80 text-blue-300 border border-blue-700/60' : 'bg-slate-800 text-slate-300 border border-slate-700'}">${c.gender}</span>
                        </div>
                        <select onchange="updateCharVoice('${c.character_name}', this.value)" class="w-full bg-[#141519] border border-[#2e3038] text-[11px] text-slate-200 rounded-lg p-1.5 font-medium focus:border-pink-500 cursor-pointer">
                            ${optionsHtml}
                        </select>
                    `;
                    membersDiv.appendChild(card);
                });

                const breakdownDiv = document.getElementById('dialogueBreakdown');
                breakdownDiv.innerHTML = '';
                (data.segments || []).slice(0, 16).forEach(s => {
                    const row = document.createElement('div');
                    row.className = `p-2 rounded-lg border text-xs ${s.speaker.toLowerCase() === 'narrator' ? 'border-slate-800 bg-slate-900/60 text-slate-400' : 'border-pink-800/60 bg-pink-950/40 text-pink-200'}`;
                    row.innerHTML = `<span class="font-bold uppercase tracking-wider text-[10px] ${s.speaker.toLowerCase() === 'narrator' ? 'text-slate-500' : 'text-pink-400'}">${s.speaker}:</span> ${s.text}`;
                    breakdownDiv.appendChild(row);
                });

                document.getElementById('castingCard').classList.remove('hidden');
                hideIndicator(`🎭 Cast identified: ${assignedChars.length} characters, ${data.segments.length} dialogue turns.`);
            } catch(e) {
                hideIndicator('Error casting story dialogue.');
            }
        }

        async function playCinematicChapter() {
            if (!currentChapter || !currentBookData) return;
            const icon = document.getElementById('btnCinematicIcon');
            const text = document.getElementById('btnCinematicText');
            const playerBar = document.getElementById('playerBar');

            playerBar.classList.remove('translate-y-full');
            if (icon) icon.innerText = '⏳';
            if (text) text.innerText = 'Casting...';
            document.getElementById('mainPlayIcon').innerText = '⏳';

            showIndicator(`🎭 Casting Director: Synthesizing full-cast cinematic drama...`);

            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${currentChapter.id}/cinematic-synthesize`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        narrator_voice: selectedVoice,
                        speed: currentSpeed,
                        voice_overrides: customVoiceOverrides
                    })
                });

                if (!res.ok) {
                    const err = await res.json();
                    throw new Error(err.detail || 'Cinematic synthesis failed');
                }

                const data = await res.json();
                audioElement.src = data.audio_url;
                audioElement.playbackRate = currentSpeed;
                currentAudioChapterId = currentChapter.id;
                await audioElement.play();

                document.getElementById('playerChapterTitle').innerText = `🎭 ${currentChapter.title}`;
                document.getElementById('playerBookTitle').innerText = currentBookData.book.title;
                document.getElementById('playerVoiceBadge').innerText = `Full-Cast (${data.characters_count} Actors)`;

                if (data.cached) {
                    hideIndicator(`⚡ Instant playback (cached drama): ${currentChapter.title}`);
                } else {
                    hideIndicator(`🎬 Full-cast drama ready: ${data.characters_count} actors, ${data.total_dialogue_turns} dialogue turns!`);
                }

                if ('mediaSession' in navigator) {
                    navigator.mediaSession.metadata = new MediaMetadata({
                        title: `${currentChapter.title} (Cinematic Drama)`,
                        artist: `Full-Cast Ensemble (${data.characters_count} Voices)`,
                        album: currentBookData.book.title
                    });
                }
            } catch (err) {
                alert(`Cinematic synthesis error: ${err.message}`);
                hideIndicator(`❌ Cinematic synthesis error: ${err.message}`);
            } finally {
                if (icon) icon.innerText = '🎭';
                if (text) text.innerText = 'Full-Cast Drama';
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

        // ==========================================================
        // Neural Audio Player Engine (Chunk 3)
        // ==========================================================
        let currentAudioChapterId = null;
        let currentSpeed = 1.0;
        let selectedVoice = "en-US-ChristopherNeural";
        let isSeeking = false;
        let isSynthesizing = false;
        const audioElement = document.getElementById('audioElement');

        function formatTime(sec) {
            if (!sec || isNaN(sec)) return "00:00";
            const m = Math.floor(sec / 60);
            const s = Math.floor(sec % 60);
            return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
        }

        async function loadSupportedVoices() {
            try {
                const res = await fetch('/api/voices');
                const data = await res.json();
                const sel = document.getElementById('voiceSelect');
                if (sel && data.voices) {
                    sel.innerHTML = '';
                    data.voices.forEach(v => {
                        const opt = document.createElement('option');
                        opt.value = v.id;
                        opt.innerText = `🎙️ ${v.name} (${v.locale.replace('en-', '')})`;
                        if (v.id === selectedVoice) opt.selected = true;
                        sel.appendChild(opt);
                    });
                }
            } catch (e) {
                console.error("Failed to load voices", e);
            }
        }
        loadSupportedVoices();

        async function playCurrentChapter() {
            if (!currentChapter) return;
            // If already playing this chapter, toggle pause/play
            if (currentAudioChapterId === currentChapter.id && audioElement.src) {
                togglePlayPause();
                return;
            }
            playChapterById(currentChapter.id);
        }

        async function playChapterById(chapterId, event) {
            if (event) event.stopPropagation();
            if (!currentBookData) return;

            const ch = currentBookData.chapters.find(c => c.id === chapterId);
            if (!ch) return;

            selectChapter(ch);
            currentAudioChapterId = chapterId;

            const playerBar = document.getElementById('playerBar');
            playerBar.classList.remove('translate-y-full');

            const disc = document.getElementById('playerDiscIcon');
            const mainPlayIcon = document.getElementById('mainPlayIcon');
            const listenBtnText = document.getElementById('btnListenText');
            const listenBtnIcon = document.getElementById('btnListenIcon');
            const chListenIcon = document.getElementById(`ch-listen-icon-${chapterId}`);

            isSynthesizing = true;
            if (mainPlayIcon) mainPlayIcon.innerText = '⏳';
            if (disc) disc.innerText = '⏳';
            if (listenBtnText) listenBtnText.innerText = 'Synthesizing...';
            if (listenBtnIcon) listenBtnIcon.innerText = '⏳';
            if (chListenIcon) chListenIcon.innerText = '⏳';

            document.getElementById('playerChapterTitle').innerText = ch.title;
            document.getElementById('playerBookTitle').innerText = currentBookData.book.title;
            const voiceShort = selectedVoice.split('-')[2] ? selectedVoice.split('-')[2].replace('Neural', '') : selectedVoice;
            document.getElementById('playerVoiceBadge').innerText = voiceShort;

            showIndicator(`🎙️ Synthesizing neural narration (${voiceShort})...`);

            try {
                const res = await fetch(`/api/books/${currentBookData.book.book_id}/chapters/${chapterId}/synthesize`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        voice: selectedVoice,
                        speed: currentSpeed,
                        use_clean_script: true
                    })
                });

                if (!res.ok) {
                    const err = await res.json();
                    throw new Error(err.detail || 'Synthesis failed');
                }

                const data = await res.json();
                const audioUrl = data.audio_url;

                const dlLink = document.getElementById('downloadAudioLink');
                if (dlLink) {
                    dlLink.href = audioUrl;
                    dlLink.download = `${ch.title}.mp3`;
                    dlLink.classList.remove('hidden');
                }

                audioElement.src = audioUrl;
                audioElement.playbackRate = currentSpeed;
                await audioElement.play();

                if (data.cached) {
                    hideIndicator(`⚡ Instant playback (cached): ${ch.title}`);
                } else {
                    hideIndicator(`✅ High-fidelity audio ready: ${ch.title}`);
                }

                if ('mediaSession' in navigator) {
                    navigator.mediaSession.metadata = new MediaMetadata({
                        title: ch.title,
                        artist: currentBookData.book.author && currentBookData.book.author !== 'Unknown' ? currentBookData.book.author : 'Neural Narrator',
                        album: currentBookData.book.title
                    });
                    navigator.mediaSession.setActionHandler('play', () => audioElement.play());
                    navigator.mediaSession.setActionHandler('pause', () => audioElement.pause());
                    navigator.mediaSession.setActionHandler('seekbackward', () => skipAudio(-15));
                    navigator.mediaSession.setActionHandler('seekforward', () => skipAudio(15));
                }
            } catch (err) {
                alert(`Speech synthesis error: ${err.message}`);
                hideIndicator(`❌ Speech synthesis error: ${err.message}`);
                if (mainPlayIcon) mainPlayIcon.innerText = '▶';
                if (disc) disc.innerText = '🎧';
                if (listenBtnText) listenBtnText.innerText = 'Listen';
                if (listenBtnIcon) listenBtnIcon.innerText = '🎧';
                if (chListenIcon) chListenIcon.innerText = '🎧';
            } finally {
                isSynthesizing = false;
            }
        }

        function togglePlayPause() {
            if (!audioElement.src || !currentAudioChapterId) {
                if (currentChapter) {
                    playChapterById(currentChapter.id);
                }
                return;
            }

            if (audioElement.paused) {
                audioElement.play();
            } else {
                audioElement.pause();
            }
        }

        function skipAudio(seconds) {
            if (!audioElement.src) return;
            audioElement.currentTime = Math.max(0, Math.min(audioElement.duration || 0, audioElement.currentTime + seconds));
        }

        const SPEEDS = [0.75, 1.0, 1.25, 1.5, 2.0];
        function cycleSpeed() {
            let idx = SPEEDS.indexOf(currentSpeed);
            if (idx === -1) idx = 1;
            currentSpeed = SPEEDS[(idx + 1) % SPEEDS.length];
            if (audioElement) audioElement.playbackRate = currentSpeed;
            document.getElementById('speedBtn').innerText = `${currentSpeed}x`;
        }

        function onVoiceChange() {
            const sel = document.getElementById('voiceSelect');
            selectedVoice = sel.value;
            const voiceShort = selectedVoice.split('-')[2] ? selectedVoice.split('-')[2].replace('Neural', '') : selectedVoice;
            document.getElementById('playerVoiceBadge').innerText = voiceShort;
            if (currentAudioChapterId && !audioElement.paused) {
                playChapterById(currentAudioChapterId);
            }
        }

        function onScrubInput() {
            isSeeking = true;
            const val = parseFloat(document.getElementById('seekScrubber').value);
            document.getElementById('currentTimeDisplay').innerText = formatTime(val);
        }

        function onScrubChange() {
            const val = parseFloat(document.getElementById('seekScrubber').value);
            audioElement.currentTime = val;
            isSeeking = false;
        }

        function toggleMute() {
            audioElement.muted = !audioElement.muted;
            document.getElementById('muteBtn').innerText = audioElement.muted ? '🔇' : '🔊';
        }

        audioElement.addEventListener('play', () => {
            document.getElementById('mainPlayIcon').innerText = '⏸';
            document.getElementById('playerDiscIcon').innerText = '🎵';
            document.getElementById('btnListenIcon').innerText = '⏸';
            document.getElementById('btnListenText').innerText = 'Pause';
            updateChapterPlayIcons(true);
        });

        audioElement.addEventListener('pause', () => {
            document.getElementById('mainPlayIcon').innerText = '▶';
            document.getElementById('playerDiscIcon').innerText = '🎧';
            document.getElementById('btnListenIcon').innerText = '🎧';
            document.getElementById('btnListenText').innerText = 'Listen';
            updateChapterPlayIcons(false);
        });

        audioElement.addEventListener('timeupdate', () => {
            if (!isSeeking && audioElement.duration) {
                document.getElementById('seekScrubber').value = audioElement.currentTime;
                document.getElementById('currentTimeDisplay').innerText = formatTime(audioElement.currentTime);
            }
        });

        audioElement.addEventListener('loadedmetadata', () => {
            document.getElementById('seekScrubber').max = audioElement.duration;
            document.getElementById('durationDisplay').innerText = formatTime(audioElement.duration);
        });

        audioElement.addEventListener('ended', () => {
            document.getElementById('mainPlayIcon').innerText = '▶';
            document.getElementById('btnListenIcon').innerText = '🎧';
            document.getElementById('btnListenText').innerText = 'Listen';
            updateChapterPlayIcons(false);
            if (currentBookData && currentAudioChapterId) {
                const idx = currentBookData.chapters.findIndex(c => c.id === currentAudioChapterId);
                if (idx >= 0 && idx < currentBookData.chapters.length - 1) {
                    const next = currentBookData.chapters[idx + 1];
                    playChapterById(next.id);
                }
            }
        });

        function updateChapterPlayIcons(isPlaying) {
            if (!currentBookData) return;
            currentBookData.chapters.forEach(c => {
                const iconSpan = document.getElementById(`ch-listen-icon-${c.id}`);
                if (iconSpan) {
                    if (c.id === currentAudioChapterId) {
                        iconSpan.innerText = isPlaying ? '⏸' : '▶';
                    } else {
                        iconSpan.innerText = '🎧';
                    }
                }
            });
        }
    </script>
</body>
</html>"""


# ==============================================================
# Model & Provider Configuration Endpoints
# ==============================================================

@app.get("/api/llm/status", response_model=ModelConfigResponse)
async def get_llm_status():
    """Returns the active provider, model, and full OpenMaus-style provider directory."""
    return llm_service.get_status()


@app.post("/api/settings/model", response_model=ModelConfigResponse)
async def update_model_config(req: UpdateModelConfigRequest):
    """Updates active provider, model name, custom base URL, and API key."""
    return llm_service.update_model_config(
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
        base_url=req.base_url
    )


@app.post("/api/settings/verify", response_model=VerifyConnectionResponse)
async def verify_model_connection(req: VerifyConnectionRequest):
    """Sends a lightweight health check to test latency and authentication."""
    res = llm_service.verify_connection(
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
        base_url=req.base_url
    )
    return VerifyConnectionResponse(**res)


# Legacy compatibility endpoints
@app.post("/api/settings/provider")
async def switch_provider_legacy(req: ProviderChangeRequest):
    success = llm_service.set_provider(req.provider)
    if not success:
        raise HTTPException(status_code=400, detail=f"Unsupported provider: '{req.provider}'")
    return llm_service.get_status()


@app.post("/api/settings/api-key")
async def set_api_key_legacy(req: ApiKeyRequest):
    llm_service.set_api_key(req.api_key, req.provider)
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": llm_service.get_status()
    }


@app.post("/api/settings/account/connect")
async def connect_provider_account(req: ConnectAccountRequest):
    """OpenMaus-style 1-click Account authentication."""
    new_status = llm_service.connect_account(
        provider_id=req.provider,
        account_name=req.account_name,
        auth_token=req.auth_token
    )
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": new_status
    }


@app.post("/api/settings/account/disconnect")
async def disconnect_provider_account(req: DisconnectAccountRequest):
    """Disconnects linked provider account."""
    new_status = llm_service.disconnect_account(provider_id=req.provider)
    return {
        "success": True,
        "configured": llm_service.is_configured(),
        "status": new_status
    }


# ==============================================================
# PDF Ingestion & Cognitive Pillars Endpoints
# ==============================================================

@app.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: UploadFile = File(...)):
    """Ingests and parses PDF, extracting chapter segments and front matter."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a PDF")

    safe_filename = file.filename.replace(" ", "_")
    saved_path = os.path.join(UPLOAD_DIR, safe_filename)
    
    with open(saved_path, "wb") as buffer:
        while chunk := await file.read(1024 * 1024):
            buffer.write(chunk)

    try:
        book_meta, chapters = pdf_service.extract_book(saved_path, file.filename)
        
        # Populate initial chapter extraction statuses
        for ch in chapters:
            ch.extraction_status = docling_service.get_chapter_status(book_meta.book_id, ch.id)

        books_db[book_meta.book_id] = {
            "metadata": book_meta,
            "chapters": {ch.id: ch for ch in chapters},
            "file_path": saved_path
        }

        # Trigger background Docling layout prefetching for chapters
        docling_service.prefetch_remaining_chapters(
            book_id=book_meta.book_id,
            chapters=chapters,
            pdf_path=saved_path
        )

        return UploadResponse(
            success=True,
            book=book_meta,
            chapters=chapters
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract PDF: {str(e)}")


@app.post("/api/books/{book_id}/refine-metadata", response_model=RefineMetadataResponse)
async def refine_metadata(book_id: str):
    """Pillar 1: Metadata Detective - Recovers Title, Subtitle, Author, and Genre."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    
    file_path = book_entry.get("file_path")
    
    cover_text = ""
    if file_path and os.path.exists(file_path):
        cover_text = pdf_service.get_cover_text(file_path, max_pages=4)

    result = llm_service.refine_book_metadata(
        cover_text,
        default_title=book_entry["metadata"].title,
        default_author=book_entry["metadata"].author
    )

    if result.get("title"):
        book_entry["metadata"].title = result["title"]
    if result.get("subtitle"):
        book_entry["metadata"].subtitle = result["subtitle"]
    if result.get("author") and result["author"] != "Unknown":
        book_entry["metadata"].author = result["author"]
    if result.get("genre"):
        book_entry["metadata"].genre = result["genre"]
    if result.get("one_sentence_description"):
        book_entry["metadata"].description = result["one_sentence_description"]

    return RefineMetadataResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/clean-script", response_model=CleanScriptResponse)
async def clean_script(book_id: str, chapter_id: str):
    """Pillar 2: Audio Script Doctor - Rewrites print text into spoken narration with selected LLM."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = book_entry["chapters"]
    chapter = chapters.get(chapter_id)
    if not chapter:
        for ch in chapters.values():
            if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
                chapter = ch
                break
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    raw_text = chapter.text or chapter.preview_text
    result = llm_service.clean_audio_script(raw_text, chapter.title)
    
    chapter.clean_script = result["clean_script"]
    return CleanScriptResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/summary", response_model=ChapterSummaryResponse)
async def chapter_summary(book_id: str, chapter_id: str):
    """Pillar 4: Study Companion - Generates 2-minute summary & takeaways with selected LLM."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = book_entry["chapters"]
    chapter = chapters.get(chapter_id)
    if not chapter:
        for ch in chapters.values():
            if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
                chapter = ch
                break
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    text_to_summarize = chapter.clean_script or chapter.text or chapter.preview_text
    result = llm_service.summarize_chapter(chapter.title, text_to_summarize)
    return ChapterSummaryResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/cast-dialogue", response_model=CastingResponse)
async def cast_dialogue(book_id: str, chapter_id: str):
    """Pillar 3: Casting Director - Identifies character dialogue turns with selected LLM."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = book_entry["chapters"]
    chapter = chapters.get(chapter_id)
    if not chapter:
        for ch in chapters.values():
            if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
                chapter = ch
                break
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    text_to_cast = chapter.clean_script or chapter.text or chapter.preview_text
    result = llm_service.cast_dialogue_segments(text_to_cast)
    # Cache cast result in book entry for instant reuse by cinematic synthesizer
    book_entry.setdefault("cast_cache", {})[chapter_id] = result
    return CastingResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/enhance-layout", response_model=EnhancedLayoutResponse)
async def enhance_chapter_layout(book_id: str, chapter_id: str):
    """Pillar 5: AI Layout Engine (Docling) - Parses active chapter on demand into structured markdown."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")

    chapters = book_entry["chapters"]
    chapter = chapters.get(chapter_id)
    if not chapter:
        for ch in chapters.values():
            if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
                chapter = ch
                break
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    pdf_path = book_entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="Source PDF file not found")

    try:
        res = docling_service.enhance_chapter(
            book_id=book_id,
            chapter_id=chapter.id,
            pdf_path=pdf_path,
            start_page=chapter.start_page,
            end_page=chapter.end_page
        )
        chapter.enhanced_layout_text = res["enhanced_layout_text"]
        chapter.extraction_status = "ready"
        
        # Trigger background prefetch for uncached sibling chapters
        docling_service.prefetch_remaining_chapters(
            book_id=book_id,
            chapters=list(chapters.values()),
            pdf_path=pdf_path
        )
        
        return EnhancedLayoutResponse(**res)
    except Exception as e:
        logger.exception("Layout enhancement failed")
        raise HTTPException(status_code=500, detail=f"Failed to enhance layout: {str(e)}")


@app.get("/api/books/{book_id}/status", response_model=BookStatusResponse)
async def get_book_status(book_id: str):
    """Real-time extraction status for all chapters of a book."""
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = book_entry["chapters"]
    status_map = {}
    ready_count = 0
    for cid in chapters.keys():
        st = docling_service.get_chapter_status(book_id, cid)
        status_map[cid] = st
        if st == "ready":
            ready_count += 1
            
    return BookStatusResponse(
        book_id=book_id,
        total_chapters=len(chapters),
        ready_chapters=ready_count,
        is_complete=(ready_count == len(chapters) and len(chapters) > 0),
        chapters_status=status_map
    )


@app.get("/api/books/{book_id}")
async def get_book(book_id: str):
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    chapters_list = list(book_entry["chapters"].values())
    for ch in chapters_list:
        if not ch.enhanced_layout_text:
            cached = docling_service.get_cached_markdown(book_id, ch.id)
            if cached:
                ch.enhanced_layout_text = cached
        ch.extraction_status = docling_service.get_chapter_status(book_id, ch.id)
    return {
        "book": book_entry["metadata"],
        "chapters": chapters_list
    }


@app.get("/api/books/{book_id}/chapters/{chapter_id}")
async def get_chapter(book_id: str, chapter_id: str):
    book_entry = get_or_rehydrate_book(book_id)
    if not book_entry:
        raise HTTPException(status_code=404, detail="Book not found")
    chapters = book_entry["chapters"]
    chapter = chapters.get(chapter_id)
    if not chapter:
        for ch in chapters.values():
            if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
                chapter = ch
                break
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    if not chapter.enhanced_layout_text:
        cached = docling_service.get_cached_markdown(book_id, chapter.id)
        if cached:
            chapter.enhanced_layout_text = cached
    chapter.extraction_status = docling_service.get_chapter_status(book_id, chapter.id)
    return chapter


# ==============================================================
# Neural Voice Synthesis & Audio Streaming Endpoints (Chunk 3)
# ==============================================================

@app.get("/api/voices", response_model=VoicesResponse)
async def get_supported_voices():
    """Returns curated list of high-quality neural voices."""
    return VoicesResponse(
        voices=tts_service.get_supported_voices(),
        default_voice=DEFAULT_VOICE
    )


@app.post("/api/books/{book_id}/chapters/{chapter_id}/synthesize", response_model=SynthesizeResponse)
async def synthesize_chapter_audio(
    book_id: str,
    chapter_id: str,
    req: Optional[SynthesizeRequest] = None
):
    """
    Synthesizes speech for the chapter using edge-tts.
    Prioritizes AI clean script if available, falls back to raw text.
    Uses deterministic caching in storage/audio/ for instant re-listening.
    """
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")
        
    chapter = chapters[chapter_id]
    request_data = req or SynthesizeRequest()
    
    # Text prioritization: narration script -> full text -> preview -> title
    if request_data.use_clean_script and chapter.clean_script:
        text_to_speak = chapter.clean_script
    else:
        text_to_speak = chapter.text or chapter.preview_text or chapter.title

    if not text_to_speak.strip():
        raise HTTPException(status_code=400, detail="Chapter has no readable text to synthesize")

    try:
        result = await tts_service.synthesize_chapter(
            book_id=book_id,
            chapter_id=chapter_id,
            text=text_to_speak,
            voice=request_data.voice or DEFAULT_VOICE,
            speed=request_data.speed or 1.0
        )
        return SynthesizeResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice synthesis error: {str(e)}")


@app.get("/api/audio/{filename}")
async def stream_audio_file(filename: str, request: Request):
    """
    HTTP Range partial-content streaming endpoint for neural audiobook MP3s.
    Enables seeking, scrubbing, and fast browser audio playback.
    """
    safe_filename = os.path.basename(filename)
    filepath = os.path.join(AUDIO_DIR, safe_filename)

    if not os.path.exists(filepath) or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Audio file not found")

    file_size = os.path.getsize(filepath)
    range_header = request.headers.get("range")

    if range_header:
        # Range header format: bytes=start-end
        range_match = re.match(r"bytes=(\d+)-(\d*)", range_header.strip())
        if not range_match:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

        start_str, end_str = range_match.groups()
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1

        if start >= file_size or end >= file_size or start > end:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{file_size}"}
            )

        content_length = (end - start) + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
            "Content-Type": "audio/mpeg",
        }
        return StreamingResponse(
            stream_file_range(filepath, start, end),
            status_code=206,
            headers=headers
        )
    else:
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Content-Type": "audio/mpeg",
        }
        return StreamingResponse(
            stream_file_range(filepath, 0, file_size - 1),
            status_code=200,
            headers=headers
        )


# ==============================================================
# Cinematic Multi-Voice Drama Endpoints (Chunk 5)
# ==============================================================

@app.get("/api/books/{book_id}/chapters/{chapter_id}/cast-assignment")
async def get_chapter_cast_assignment(
    book_id: str,
    chapter_id: str,
    narrator_voice: Optional[str] = DEFAULT_VOICE
):
    """
    Returns detected characters with automatic gender-based voice assignments.
    Provides candidate voices for user customization in the UI.
    """
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    cast_cache = books_db[book_id].get("cast_cache", {}).get(chapter_id)
    if cast_cache is None:
        text_to_cast = chapter.clean_script or chapter.text or chapter.preview_text
        cast_cache = llm_service.cast_dialogue_segments(text_to_cast)
        books_db[book_id].setdefault("cast_cache", {})[chapter_id] = cast_cache

    characters = cast_cache.get("characters", [])
    voice_map = cinematic_service.assign_character_voices(
        characters,
        narrator_voice=narrator_voice or DEFAULT_VOICE
    )

    return {
        "chapter_id": chapter_id,
        "book_id": book_id,
        "narrator_voice": narrator_voice or DEFAULT_VOICE,
        "total_segments": len(cast_cache.get("segments", [])),
        "characters": list(voice_map.values()),
        "available_voices": SUPPORTED_VOICES
    }


@app.post("/api/books/{book_id}/chapters/{chapter_id}/cinematic-synthesize", response_model=CinematicSynthesizeResponse)
async def synthesize_cinematic_chapter_audio(
    book_id: str,
    chapter_id: str,
    req: Optional[CinematicSynthesizeRequest] = None
):
    """
    Synthesizes full-cast cinematic drama audiobook track.
    Identifies characters, casts distinct male/female neural voices,
    and stitches individual dialogue turns into a seamless audio production.
    """
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    req = req or CinematicSynthesizeRequest()
    narrator_voice = req.narrator_voice or DEFAULT_VOICE

    # 1. Retrieve or run dialogue casting
    cast_cache = books_db[book_id].get("cast_cache", {}).get(chapter_id)
    if cast_cache is None:
        text_to_cast = chapter.clean_script or chapter.text or chapter.preview_text
        if not text_to_cast.strip():
            raise HTTPException(status_code=400, detail="Chapter has no readable text")
        cast_cache = llm_service.cast_dialogue_segments(text_to_cast)
        books_db[book_id].setdefault("cast_cache", {})[chapter_id] = cast_cache

    segments = cast_cache.get("segments", [])
    characters = cast_cache.get("characters", [])

    # If no dialogue turns were detected, fall back to single narrator segment
    if not segments:
        text_to_read = chapter.clean_script or chapter.text or chapter.preview_text
        segments = [{"speaker": "Narrator", "gender": "neutral", "text": text_to_read}]
        characters = [{"name": "Narrator", "gender": "neutral"}]

    # 2. Assign voices with optional overrides
    voice_dict = cinematic_service.assign_character_voices(
        characters=characters,
        narrator_voice=narrator_voice,
        voice_overrides=req.voice_overrides
    )
    # Mapping of name -> voice_id
    speaker_to_voice = {name: data["voice_id"] for name, data in voice_dict.items()}
    speaker_to_voice["narrator"] = narrator_voice
    speaker_to_voice["Narrator"] = narrator_voice

    try:
        result = await cinematic_service.synthesize_cinematic_chapter(
            book_id=book_id,
            chapter_id=chapter_id,
            segments=segments,
            character_voices=speaker_to_voice,
            speed=req.speed or 1.0
        )
        return CinematicSynthesizeResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cinematic multi-voice synthesis failed: {str(e)}")


# Serve Next.js Echo frontend static build (unified single-server architecture)
FRONTEND_OUT_DIR = os.path.join(os.path.dirname(BASE_DIR), "frontend", "out")
if os.path.exists(FRONTEND_OUT_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_OUT_DIR, html=True), name="echo-frontend")
else:
    @app.get("/", response_class=HTMLResponse)
    async def fallback_home():
        return await home_test_ui()
