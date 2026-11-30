/** The host supplies opaque IDs. Neither a user-entered name nor a raw path crosses this boundary. */
export function listenerPathParts(profile: unknown, workspace: unknown): string[] | null {
  const id = profile ?? 'default'
  const validId = (value: unknown): value is string =>
    typeof value === 'string' && value.length === 32 && /^[0-9a-f]{32}$/.test(value)
  if (id !== 'default' && !validId(id)) return null
  if (workspace != null && !validId(workspace)) return null
  const parts = id === 'default' ? [] : ['listeners', id]
  if (workspace != null) parts.push('workspaces', workspace)
  return parts
}
