import React, { useId } from 'react';

interface ChoiceButtonsProps<T extends string | number> {
  label: string;
  hint?: string;
  options: readonly { value: T; name: string }[];
  value: T;
  onChange: (value: T) => void;
  disabled?: boolean;
}

/** One of a few. Themed buttons instead of a system dropdown: its dropdown's grey highlight can't take the theme's colours. */
export function ChoiceButtons<T extends string | number>({ label, hint, options, value, onChange, disabled = false }: ChoiceButtonsProps<T>) {
  const id = useId();
  const known = options.some((o) => o.value === value);
  return (
    <div>
      <span id={id} className="block text-sm text-ink">
        {label}
      </span>
      {hint && <p className="text-xs text-muted">{hint}</p>}
      <div
        role="radiogroup"
        aria-labelledby={id}
        className="mt-1.5 flex flex-wrap gap-2"
        onKeyDown={(e) => {
          if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'].includes(e.key) || options.length === 0 || disabled) return;
          e.preventDefault();
          const at = options.findIndex((o) => o.value === value);
          const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1;
          const next = (at + step + options.length) % options.length;
          onChange(options[next].value);
          (e.currentTarget.children[next] as HTMLElement | undefined)?.focus();
        }}
      >
        {options.map((o, i) => {
          const on = o.value === value;
          return (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={on}
              tabIndex={on || (!known && i === 0) ? 0 : -1}
              disabled={disabled}
              onClick={() => onChange(o.value)}
              className={`min-w-[4.5rem] rounded border px-4 py-1.5 text-sm outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] disabled:opacity-50 ${
                on ? 'border-ink bg-ink text-paper' : 'border-hairline bg-page text-ink hover:border-ink'
              }`}
            >
              {o.name}
            </button>
          );
        })}
      </div>
    </div>
  );
}
