'use client';

import { useState } from 'react';

type TagInputProps = {
  label: string;
  values: string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  allowNA?: boolean;
};

/**
 * Chip-style multi-value input for likes/dislikes/food preferences and,
 * with `allowNA`, for the health fields that must support an explicit
 * "N/A" rather than being left blank (spec requirement - health fields are
 * structured tag fields with N/A support, not one giant text box).
 */
export function TagInput({ label, values, onChange, placeholder, allowNA }: TagInputProps) {
  const [draft, setDraft] = useState('');

  function addTag(raw: string) {
    const tag = raw.trim();
    if (!tag) return;
    if (tag.toUpperCase() === 'N/A') {
      onChange(['N/A']);
    } else if (!values.includes(tag)) {
      onChange([...values.filter((v) => v.toUpperCase() !== 'N/A'), tag]);
    }
    setDraft('');
  }

  function removeTag(tag: string) {
    onChange(values.filter((v) => v !== tag));
  }

  return (
    <div>
      <div className="flex items-center justify-between">
        <label className="text-sm font-semibold">{label}</label>
        {allowNA ? (
          <button
            type="button"
            onClick={() => addTag('N/A')}
            className="text-xs font-semibold text-[#7c8277] hover:text-[#536b45]"
          >
            Mark N/A
          </button>
        ) : null}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md border border-[#d7cebf] bg-[#fbfaf7] px-3 py-2">
        {values.map((tag) => (
          <span
            key={tag}
            className="flex items-center gap-1 rounded-full bg-[#dfe8d2] px-2 py-1 text-xs font-semibold text-[#405238]"
          >
            {tag}
            <button
              type="button"
              onClick={() => removeTag(tag)}
              aria-label={`Remove ${tag}`}
              className="text-[#405238]/70 hover:text-[#405238]"
            >
              &times;
            </button>
          </span>
        ))}
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ',') {
              event.preventDefault();
              addTag(draft);
            }
          }}
          onBlur={() => addTag(draft)}
          placeholder={values.length === 0 ? placeholder : ''}
          className="min-w-[8rem] flex-1 bg-transparent text-sm outline-none"
        />
      </div>
    </div>
  );
}
