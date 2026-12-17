import { describe, expect, it } from 'vitest'
import { decodeBank, defaults, draw, factory } from './pulseBanks'

describe('Pulse FX banks', () => {
  it('round-trips 36 slots per lane and renders every preview', () => {
    const data = { version: 1, knobs: defaults, bank: factory() }
    const {bank, knobs} = decodeBank(JSON.stringify(data))
    expect(bank).toEqual(data.bank)
    for (const lane of ['time','volume'] as const) {
      expect(bank[lane]).toHaveLength(36)
      for (const slot of bank[lane]) {
        expect(draw(slot.points, lane==='time'?8:1)).not.toMatch(/NaN|Infinity/)
      }
    }
    expect(bank.time[knobs.timeSlot].name).toBe('Half speed')
    expect(bank.volume[knobs.volumeSlot].name).toBe('Full')
  })
  it('rejects unsorted nodes, invalid beat lengths, and out-of-range controls', () => {
    const data = {version:1, knobs:{...defaults}, bank:factory()}
    for (const change of [{beats:0},{bpm:300},{volumeSlot:36},{timeMix:2},{phase:8}]) {
      expect(()=>decodeBank(JSON.stringify({...data,knobs:{...data.knobs,...change}}))).toThrow()
    }
    data.bank.time[0].points.splice(1,0,[.6,2,'line'],[.4,1,'line'])
    expect(()=>decodeBank(JSON.stringify(data))).toThrow()
  })
})
