import { describe, expect, it } from 'vitest'
import { resolveAgentStatusTerminalTitle } from './agent-status-terminal-title'

const AGENTS = [
  ['cursor', 'Cursor Agent', 'Cursor - action required', 'Cursor ready'],
  ['opencode', 'OpenCode', 'OpenCode - action required', 'OpenCode ready'],
  ['droid', 'Droid', 'Droid - action required', 'Droid ready'],
  ['hermes', 'Hermes', 'Hermes - action required', 'Hermes ready']
] as const

describe('resolveAgentStatusTerminalTitle', () => {
  describe.each(AGENTS)('%s', (agentType, working, permission, ready) => {
    it('shows the ready title when the turn is done', () => {
      for (const title of [`\u2839 ${working}`, `\u280b ${working}`, working, permission, ready]) {
        expect(resolveAgentStatusTerminalTitle({ agentType, state: 'done' }, title)).toBe(ready)
      }
    })

    it('shows the action-required title while the agent waits for the user', () => {
      for (const state of ['waiting', 'blocked'] as const) {
        expect(resolveAgentStatusTerminalTitle({ agentType, state }, `\u280b ${working}`)).toBe(
          permission
        )
      }
    })

    it('keeps a descriptive title after the turn', () => {
      expect(
        resolveAgentStatusTerminalTitle({ agentType, state: 'done' }, 'Refactor the parser')
      ).toBe('Refactor the parser')
    })

    it('keeps the title while the agent is working', () => {
      const title = `\u2839 ${working}`
      expect(resolveAgentStatusTerminalTitle({ agentType, state: 'working' }, title)).toBe(title)
    })
  })

  it.each(['done', 'waiting', 'blocked', 'working'] as const)(
    'does not change titles of other agents (%s)',
    (state) => {
      for (const agentType of ['codex', 'claude', undefined]) {
        expect(resolveAgentStatusTerminalTitle({ agentType, state }, '\u280b Codex')).toBe(
          '\u280b Codex'
        )
      }
      expect(resolveAgentStatusTerminalTitle({ agentType: 'codex', state }, undefined)).toBe(
        undefined
      )
    }
  )
})
