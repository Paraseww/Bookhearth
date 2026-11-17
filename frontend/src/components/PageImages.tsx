'use client';

import React from 'react';
import { pageImageUrl } from '@/lib/api';

interface PageImagesProps {
  bookId: string;
  pages: number[];
  title: string;
  isDark?: boolean;
}

/** Front pages (cover, contents, copyright) shown exactly as printed in the PDF. */
export const PageImages: React.FC<PageImagesProps> = ({ bookId, pages, title, isDark = false }) => (
  <div className="space-y-6">
    {pages.map((page) => (
      // Plain <img>: the app is a static export served by FastAPI, so next/image cannot optimise it.
      // eslint-disable-next-line @next/next/no-img-element
      <img
        key={page}
        src={pageImageUrl(bookId, page)}
        alt={`${title}, page ${page}`}
        loading="lazy"
        className={`w-full h-auto rounded-md border shadow-sm bg-white ${
          isDark ? 'border-[#282D37]' : 'border-black/10'
        }`}
      />
    ))}
  </div>
);
