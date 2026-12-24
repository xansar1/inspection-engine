export type SafetyStatus = "Cleared" | "Hold" | "Not assessed";

// vehicle_ratings.safety_clearance is 'blocked', 'conditional' or 'cleared'.
export function getSafetyStatus(
  value: string | null | undefined
): SafetyStatus {
  if (value === "cleared") return "Cleared";
  if (value === "blocked" || value === "conditional") return "Hold";
  return "Not assessed";
}
