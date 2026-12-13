export function pageRange(start: number, end?: number | null): string {
  return end && end > start ? `${start}–${end}` : String(start);
}
