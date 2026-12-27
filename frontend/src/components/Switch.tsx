import React from 'react';

const FOCUS =
  'outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

/** One choice that is on or off, with its name and a short hint. */
export const Switch: React.FC<{
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
}> = ({ label, hint, checked, onChange, disabled = false }) => (
  <div className="flex items-start justify-between gap-4">
    <div>
      <p className="text-sm text-ink">{label}</p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`shrink-0 rounded border border-ink px-3 py-1 font-serif text-sm disabled:opacity-50 ${FOCUS} ${
        checked ? 'bg-ink text-paper' : 'bg-paper text-ink'
      }`}
    >
      {checked ? 'On' : 'Off'}
    </button>
  </div>
);
