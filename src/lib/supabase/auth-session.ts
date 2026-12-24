// Supabase reports "nobody is signed in" as an error rather than a null user.
// Callers should treat it as a normal signed-out state, not as a failure.
export function isMissingSession(error: { name?: string } | null | undefined) {
  return error?.name === "AuthSessionMissingError";
}
