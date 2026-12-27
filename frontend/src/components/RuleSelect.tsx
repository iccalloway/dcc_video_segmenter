import { FreeGuardRule } from "../api";

/** Which stones are protected early in an end. */
export function RuleSelect({ value, onChange, disabled }: {
  value: FreeGuardRule; onChange: (rule: FreeGuardRule) => void; disabled?: boolean;
}) {
  return (
    <select value={value} disabled={disabled} aria-label="Free guard zone"
      onChange={(e) => onChange(e.target.value as FreeGuardRule)}
      title="Which stones can't be taken out early in an end. Four rock: the other team's guards, until stone 5. Five rock: until stone 6. Doubles (modified free guard zone): any stone, until stone 4.">
      <option value="four">Four rock</option>
      <option value="five">Five rock</option>
      <option value="doubles">Doubles</option>
      <option value="off">Don't check</option>
    </select>
  );
}
