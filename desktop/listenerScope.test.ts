import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { listenerPathParts } from './listenerScope.js'

describe('native workspace cache directories', () => {
  const profile = '3'.repeat(32), workspace = 'a'.repeat(32)
  it('preserves the original default and listener paths for older backends', () => {
    expect(listenerPathParts(undefined, undefined)).toEqual([])
    expect(listenerPathParts(profile, null)).toEqual(['listeners', profile])
  })
  it('nests a workspace under the active listener on Windows and POSIX', () => {
    expect(listenerPathParts('default', workspace)).toEqual(['workspaces', workspace])
    const parts = listenerPathParts(profile, workspace)!
    expect(path.win32.join('D:\\runtime', ...parts)).toBe(`D:\\runtime\\listeners\\${profile}\\workspaces\\${workspace}`)
    expect(path.posix.join('/runtime', ...parts)).toBe(`/runtime/listeners/${profile}/workspaces/${workspace}`)
  })
  it.each(['../outside', 'C:\\outside', 'name', 'default', workspace + '\n'])('rejects a non-ID workspace', (value) => {
    expect(listenerPathParts('default', value)).toBeNull()
  })
})
