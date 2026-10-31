import os
import shutil
import re
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from app.models import (
    UploadResponse, Chapter, BookMetadata,
    RefineMetadataResponse, CleanScriptResponse,
    ChapterSummaryResponse, CastingResponse,
    ModelConfigResponse, UpdateModelConfigRequest,
    VerifyConnectionRequest, VerifyConnectionResponse,
    ApiKeyRequest, ProviderChangeRequest
)
from app.services.pdf_service import PDFService
from app.services.llm_service import UniversalAIGateway, LLMService

app = FastAPI(
    title="Intelligent PDF-to-Audiobook API",
    description="Universal AI Gateway with OpenMaus-style dynamic model and provider routing.",
    version="2.1.0"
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
STORAGE_DIR = os.path.join(BASE_DIR, "storage")
UPLOAD_DIR = os.path.join(STORAGE_DIR, "uploads")
AUDIO_DIR = os.path.join(STORAGE_DIR, "audio")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(AUDIO_DIR, exist_ok=True)

# In-memory store & services
books_db: Dict[str, Dict[str, Any]] = {}
pdf_service = PDFService(storage_dir=STORAGE_DIR)
llm_service = UniversalAIGateway()


@app.get("/", response_class=HTMLResponse)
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
    <div class="max-w-6xl mx-auto px-4 py-8">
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
                        
                        <!-- 4 Cognitive Pillars Toolbar -->
                        <div class="flex flex-wrap items-center gap-2">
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

                    <!-- Casting Director Card -->
                    <div id="castingCard" class="hidden mb-4 p-4 rounded-xl bg-slate-950 border border-pink-900/50 text-sm shadow-inner">
                        <div class="flex items-center justify-between mb-2">
                            <span class="text-xs font-bold text-pink-400 uppercase tracking-wider">🎭 Casting Director: Character Roles & Dialogue</span>
                            <button onclick="document.getElementById('castingCard').classList.add('hidden')" class="text-xs text-slate-500 hover:text-slate-300">✕</button>
                        </div>
                        <div id="castMembers" class="flex flex-wrap gap-2 mb-3"></div>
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
            
            switchViewTab('original');
            document.getElementById('summaryCard').classList.add('hidden');
            document.getElementById('castingCard').classList.add('hidden');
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

        // Pillar 3: Casting Director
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
                
                const membersDiv = document.getElementById('castMembers');
                membersDiv.innerHTML = '';
                (data.characters || []).forEach(c => {
                    const badge = document.createElement('span');
                    badge.className = `px-2 py-0.5 rounded-full text-[11px] font-semibold border ${c.gender === 'female' ? 'bg-pink-950/80 border-pink-700 text-pink-300' : c.gender === 'male' ? 'bg-blue-950/80 border-blue-700 text-blue-300' : 'bg-slate-800 border-slate-700 text-slate-300'}`;
                    badge.innerText = `👤 ${c.name} (${c.gender})`;
                    membersDiv.appendChild(badge);
                });

                const breakdownDiv = document.getElementById('dialogueBreakdown');
                breakdownDiv.innerHTML = '';
                (data.segments || []).slice(0, 12).forEach(s => {
                    const row = document.createElement('div');
                    row.className = `p-2 rounded-lg border text-xs ${s.speaker === 'narrator' ? 'border-slate-800 bg-slate-900/60 text-slate-400' : 'border-indigo-800/60 bg-indigo-950/40 text-indigo-200'}`;
                    row.innerHTML = `<span class="font-bold uppercase tracking-wider text-[10px] ${s.speaker === 'narrator' ? 'text-slate-500' : 'text-indigo-400'}">${s.speaker}:</span> ${s.text}`;
                    breakdownDiv.appendChild(row);
                });

                document.getElementById('castingCard').classList.remove('hidden');
                hideIndicator(`🎭 Cast identified: ${data.characters.length} characters, ${data.segments.length} dialogue turns.`);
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


@app.post("/api/books/{book_id}/refine-metadata", response_model=RefineMetadataResponse)
async def refine_metadata(book_id: str):
    """Pillar 1: Metadata Detective - Recovers Title, Subtitle, Author, and Genre."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    book_entry = books_db[book_id]
    file_path = book_entry.get("file_path")
    
    cover_text = ""
    if file_path and os.path.exists(file_path):
        import pymupdf as fitz
        doc = fitz.open(file_path)
        cover_text = "\n\n".join([doc[p].get_text("text") for p in range(min(4, doc.page_count))])
        doc.close()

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
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    raw_text = chapter.text or chapter.preview_text
    result = llm_service.clean_audio_script(raw_text, chapter.title)
    
    chapter.clean_script = result["clean_script"]
    return CleanScriptResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/summary", response_model=ChapterSummaryResponse)
async def chapter_summary(book_id: str, chapter_id: str):
    """Pillar 4: Study Companion - Generates 2-minute summary & takeaways with selected LLM."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    text_to_summarize = chapter.clean_script or chapter.text or chapter.preview_text
    result = llm_service.summarize_chapter(chapter.title, text_to_summarize)
    return ChapterSummaryResponse(**result)


@app.post("/api/books/{book_id}/chapters/{chapter_id}/cast-dialogue", response_model=CastingResponse)
async def cast_dialogue(book_id: str, chapter_id: str):
    """Pillar 3: Casting Director - Identifies character dialogue turns with selected LLM."""
    if book_id not in books_db:
        raise HTTPException(status_code=404, detail="Book not found")
    
    chapters = books_db[book_id]["chapters"]
    if chapter_id not in chapters:
        raise HTTPException(status_code=404, detail="Chapter not found")

    chapter = chapters[chapter_id]
    text_to_cast = chapter.clean_script or chapter.text or chapter.preview_text
    result = llm_service.cast_dialogue_segments(text_to_cast)
    return CastingResponse(**result)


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
