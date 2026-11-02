'use client';

import React, { useState, useRef } from 'react';
import { UploadCloud, FileText, CheckCircle2, AlertCircle, Loader2 } from 'lucide-react';
import { uploadPdf } from '@/lib/api';
import { BookMetadata, Chapter } from '@/lib/types';

interface PdfUploaderProps {
  onUploadSuccess: (data: { metadata: BookMetadata; chapters: Chapter[] }) => void;
}

export const PdfUploader: React.FC<PdfUploaderProps> = ({ onUploadSuccess }) => {
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const files = e.dataTransfer.files;
    if (files && files[0]) {
      await processFile(files[0]);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      await processFile(e.target.files[0]);
    }
  };

  const processFile = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Please upload a valid PDF document.');
      return;
    }

    if (file.size > 150 * 1024 * 1024) {
      setError('File size exceeds the 150MB limit.');
      return;
    }

    setError(null);
    setIsUploading(true);
    setUploadStatus('Uploading PDF and extracting chapter structures with PyMuPDF...');

    try {
      const result = await uploadPdf(file);
      setUploadStatus(`Extracted ${result.chapters?.length || 0} chapters successfully!`);
      onUploadSuccess({
        metadata: result.book,
        chapters: result.chapters,
      });
    } catch (err: any) {
      setError(err.message || 'Failed to parse PDF. Please verify the document format.');
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="w-full">
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => !isUploading && fileInputRef.current?.click()}
        className={`relative overflow-hidden group cursor-pointer rounded-3xl border-2 border-dashed p-8 sm:p-12 text-center transition-all duration-300 ${isDragging
            ? 'border-indigo-500 bg-indigo-500/10 scale-[1.01]'
            : 'border-slate-800 hover:border-indigo-500/60 bg-gradient-to-b from-[#131722]/80 to-[#0e121b]/80 hover:bg-[#161B26]'
          }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf"
          onChange={handleFileChange}
          className="hidden"
          disabled={isUploading}
        />

        {/* Ambient background glow */}
        <div className="absolute inset-0 bg-radial-gradient from-indigo-500/5 via-transparent to-transparent opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none" />

        <div className="flex flex-col items-center justify-center max-w-md mx-auto">
          {/* Animated Icon */}
          <div className="w-16 h-16 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center mb-5 text-indigo-400 group-hover:scale-110 group-hover:text-indigo-300 transition-all">
            {isUploading ? (
              <Loader2 className="w-8 h-8 animate-spin text-indigo-400" />
            ) : (
              <UploadCloud className="w-8 h-8" />
            )}
          </div>

          <h3 className="text-lg sm:text-xl font-bold text-slate-100 group-hover:text-white transition-colors">
            {isUploading ? 'Analyzing & Segmenting Book...' : 'Drop your PDF book here'}
          </h3>

          <p className="text-slate-400 text-xs sm:text-sm mt-2 leading-relaxed">
            Upload any textbook, novel, research paper, or essay (up to 150MB). PyMuPDF will
            automatically isolate chapters, front-matter, and headings.
          </p>

          <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              disabled={isUploading}
              className="px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-semibold text-xs sm:text-sm shadow-lg shadow-indigo-600/30 transition-all flex items-center gap-2"
            >
              <FileText className="w-4 h-4" />
              <span>{isUploading ? 'Processing...' : 'Browse Computer'}</span>
            </button>
          </div>

          {/* Status Message */}
          {uploadStatus && !error && (
            <div className="mt-4 flex items-center gap-2 text-xs font-medium text-emerald-400 bg-emerald-500/10 px-3.5 py-1.5 rounded-full border border-emerald-500/20">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>{uploadStatus}</span>
            </div>
          )}

          {/* Error Message */}
          {error && (
            <div className="mt-4 flex items-center gap-2 text-xs font-medium text-rose-400 bg-rose-500/10 px-3.5 py-1.5 rounded-full border border-rose-500/20">
              <AlertCircle className="w-3.5 h-3.5" />
              <span>{error}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
