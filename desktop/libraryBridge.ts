import '../web/player/library-view.js'
import '../web/player/library-view.css'
import type { LibraryPage, LibraryRow } from './shared'

export type LibraryController = { search(query?: string, immediate?: boolean): void; destroy(): void }
type LibraryAction = { label: string; run(button: HTMLButtonElement): void }

export const libraryView = (globalThis as unknown as { MarianaLibraryView: {
  findQuery(line: string): string | null
  commandShortcut(event: KeyboardEvent): boolean
  mount(options: {
    input: HTMLInputElement
    list: HTMLUListElement
    status: HTMLParagraphElement
    more: HTMLButtonElement
    load(query: string, offset: number): Promise<LibraryPage>
    actions(row: LibraryRow): LibraryAction[]
  }): LibraryController
} }).MarianaLibraryView
