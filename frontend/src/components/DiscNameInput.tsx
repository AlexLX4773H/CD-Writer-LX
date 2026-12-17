import { RotateCcw } from "lucide-react";
import { getDiscInputValue } from "../utils/format";

interface DiscNameInputProps {
  disc: {
    disc_index: number;
    proposed_disc_name?: string;
    custom_disc_name?: string | null;
  };
  onRenameDisc: (discIndex: number, nextName: string | null) => void;
  className?: string;
}

export function DiscNameInput({ disc, onRenameDisc, className = "" }: DiscNameInputProps) {
  const inputValue = getDiscInputValue(disc);
  const proposed = disc.proposed_disc_name?.trim() || `Disc ${disc.disc_index}`;
  const isCustom =
    disc.custom_disc_name !== undefined &&
    disc.custom_disc_name !== null &&
    disc.custom_disc_name.trim() !== "" &&
    disc.custom_disc_name.trim() !== proposed;

  return (
    <div className={`inline-flex items-center gap-1 ${className}`}>
      <input
        type="text"
        value={inputValue}
        onChange={(e) => onRenameDisc(disc.disc_index, e.target.value)}
        onBlur={(e) => {
          const trimmed = e.target.value.trim();
          if (!trimmed || trimmed === proposed) {
            onRenameDisc(disc.disc_index, null);
          } else if (trimmed !== e.target.value) {
            onRenameDisc(disc.disc_index, trimmed);
          }
        }}
        placeholder={proposed}
        aria-label={`Disc ${disc.disc_index} name`}
        title="Edit disc name (used across Planner, Cover Studio, and .dxp/.etdx exports)"
        className="w-full rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-0.5 text-xs font-bold text-[var(--ink-primary)] focus:outline-none focus:ring-1 focus:ring-[var(--bd-accent)]"
      />
      {isCustom && (
        <button
          type="button"
          onClick={() => onRenameDisc(disc.disc_index, null)}
          title={`Reset to proposed name (${proposed})`}
          className="shrink-0 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] p-1 text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]"
        >
          <RotateCcw className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}
