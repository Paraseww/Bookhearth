'use client';

import React from 'react';
import { HIGHLIGHT_COLORS, MAX_NOTE, savesNote, type HighlightColor } from '@/lib/highlights';
import type { BarState } from './usePageHighlights';

const NAMES: Record<HighlightColor, string> = { yellow: 'yellow', green: 'green', blue: 'blue', pink: 'pink' };

/** Keeps the bar on screen: centred on `x`, above `y` (or at `y` when there is no room above). */
function place(x: number, y: number, width: number): React.CSSProperties {
  const vw = typeof window === 'undefined' ? 1024 : window.innerWidth;
  const left = Math.min(Math.max(8, x - width / 2), vw - width - 8);
  return y < 56 ? { left, top: Math.max(8, y + 28) } : { left, top: y, transform: 'translateY(-100%)' };
}

/**
 * The small dark bar over a selection or a highlight: four colours and "Note" (and "Remove" on a highlight); or the
 * note card. Pressing its buttons never clears the selection.
 */
export const HighlightBar: React.FC<{
  bar: BarState;
  onColor: (c: HighlightColor) => void;
  onNote: () => void;
  onRemove: () => void;
  onSaveNote: (text: string) => void;
  onClose: () => void;
}> = ({ bar, onColor, onNote, onRemove, onSaveNote, onClose }) => {
  const [note, setNote] = React.useState(bar.kind === 'note' ? bar.h.note ?? '' : '');
  const noteId = bar.kind === 'note' ? bar.h.id : '';
  React.useEffect(() => {
    if (bar.kind === 'note') setNote(bar.h.note ?? '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [noteId]);

  const keep = (e: React.MouseEvent | React.PointerEvent) => e.preventDefault();

  if (bar.kind === 'note') {
    return (
      <div
        role="dialog"
        aria-label="Note on this highlight"
        style={{ position: 'fixed', zIndex: 60, width: 300, ...place(bar.x, bar.y, 300) }}
        className="rounded border border-ink bg-paper p-3 font-serif text-sm text-ink"
      >
        <p className="mb-2 line-clamp-2 italic text-muted">&ldquo;{bar.h.text}&rdquo;</p>
        <textarea
          autoFocus
          value={note}
          maxLength={MAX_NOTE}
          onChange={(e) => setNote(e.target.value.slice(0, MAX_NOTE))}
          onKeyDown={(e) => {
            if (savesNote({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing })) {
              e.preventDefault();
              onSaveNote(note);
            }
          }}
          rows={4}
          placeholder="Your note… (Enter to save, Shift+Enter for a new line)"
          className="w-full resize-y rounded border border-hairline bg-page p-2 leading-relaxed placeholder:italic placeholder:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        />
        <div className="mt-2 flex items-center justify-between gap-2">
          <span className="text-xs text-muted">{note.length > MAX_NOTE - 500 ? `${note.length} / ${MAX_NOTE}` : ''}</span>
          <span className="flex gap-2">
            <button type="button" onClick={onClose} className="rounded px-3 py-1 hover:bg-page">
              Cancel
            </button>
            <button type="button" onClick={() => onSaveNote(note)} className="rounded border border-ink px-3 py-1 hover:bg-page">
              Save
            </button>
          </span>
        </div>
      </div>
    );
  }

  const current = bar.kind === 'edit' ? bar.h.color : null;
  const width = bar.kind === 'edit' ? 250 : 190;
  return (
    <div
      role="toolbar"
      aria-label={bar.kind === 'edit' ? 'Change this highlight' : 'Highlight the selected words'}
      onMouseDown={keep}
      style={{ position: 'fixed', zIndex: 60, background: 'var(--ink)', color: 'var(--paper)', ...place(bar.x, bar.y, width) }}
      className="flex items-center gap-1 rounded-md px-1.5 py-1 font-serif text-sm"
    >
      {HIGHLIGHT_COLORS.map((c) => (
        <button
          key={c}
          type="button"
          onMouseDown={keep}
          onClick={() => onColor(c)}
          aria-label={`Highlight ${NAMES[c]}`}
          aria-pressed={current === c}
          className="grid h-7 w-7 place-items-center rounded-full outline-offset-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--paper)]"
        >
          <span
            aria-hidden="true"
            className="block h-4 w-4 rounded-full"
            style={{ background: `var(--hl-${c})`, border: `${current === c ? 3 : 1.5}px solid var(--paper)` }}
          />
        </button>
      ))}
      <button type="button" onMouseDown={keep} onClick={onNote} className="rounded px-2 py-1 hover:opacity-80">
        Note
      </button>
      {bar.kind === 'edit' && (
        <button type="button" onMouseDown={keep} onClick={onRemove} className="rounded px-2 py-1 hover:opacity-80">
          Remove
        </button>
      )}
    </div>
  );
};
