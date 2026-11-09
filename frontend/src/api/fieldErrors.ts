/** Turns the `details` of a 422 response into one message per form field. */
export type FieldErrors = Readonly<Record<string, string>>;

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function sentence(text: string): string {
  const trimmed = text.trim();
  const capitalised = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(capitalised) ? capitalised : `${capitalised}.`;
}

function messageFor(type: unknown, message: string, context: Record<string, unknown> | null) {
  const minimum = context?.min_length;
  const maximum = context?.max_length;
  if (type === "missing") return "Required.";
  if (type === "string_too_short" && typeof minimum === "number") {
    return minimum === 1 ? "Required." : `Must be at least ${minimum} characters.`;
  }
  if (type === "string_too_long" && typeof maximum === "number") {
    return `Must be at most ${maximum} characters.`;
  }
  return sentence(message.replace(/^Value error, /, ""));
}

/** Only errors about the request body name a form field; the first error per field wins. */
export function fieldErrorsFrom(details: unknown): FieldErrors {
  if (!Array.isArray(details)) return {};
  const fields: Record<string, string> = {};
  for (const detail of details) {
    const item = asRecord(detail);
    const location = item?.loc;
    if (!item || !Array.isArray(location) || location[0] !== "body") continue;
    const field = location[1];
    if (typeof field !== "string" || typeof item.msg !== "string" || Object.hasOwn(fields, field))
      continue;
    fields[field] = messageFor(item.type, item.msg, asRecord(item.ctx));
  }
  return fields;
}
