export type Song = { uri: string; title: string; subtitle: string; artwork: string }
export type Card = Song & { tag: string; name: string; icon: string; primary: string; secondary: string }
export type Speaker = { id: string; name: string; kind: 'bluetooth' | 'usb' | 'hdmi' | 'builtin' | 'other'; active: boolean; known: boolean }
export type Status = 'idle' | 'playing' | 'paused'
export type State = { cards: Card[]; status: Status; now: string | null; on_reader: string | null; simulated: boolean }
export type Settings = { reader: 'simulated' | 'pn532'; music: 'simulated' | 'spotify'; speakers: 'simulated' | 'system' }
export type Event =
  | { type: 'playback'; status: Status; tag: string | null }
  | { type: 'scanned'; tag: string; known: boolean }
  | { type: 'unknown_tag'; tag: string }
  | { type: 'problem'; message: string }
  | { type: 'reader'; tag: string | null }
  | { type: 'cards' }
  | { type: 'speakers' }

async function call(method: string, path: string, body?: unknown): Promise<Response> {
  let r: Response
  try {
    r = await fetch('/api' + path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error("Can't reach Cassetta. Is it turned on?")
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => null))?.detail
    throw new Error(typeof detail === 'string' ? detail : 'Something went wrong. Try again.')
  }
  return r
}
const get = async (path: string) => (await call('GET', path)).json()
const post = async (path: string, body?: unknown) => (await call('POST', path, body)).json()
const card = (tag: string) => `/cards/${encodeURIComponent(tag)}`

export const api = {
  state: (): Promise<State> => get('/state'),
  save: ({ tag, ...rest }: Card) => call('PUT', card(tag), rest),
  remove: (tag: string) => call('DELETE', card(tag)),
  play: (tag: string) => post(card(tag) + '/play'),
  pause: () => post('/pause'),
  resume: () => post('/resume'),
  scan: (on: boolean) => post('/scan', { on }),
  tap: (tag?: string) => post('/simulate/tap', { tag }),
  lift: () => post('/simulate/lift'),
  songs: (q: string): Promise<Song[]> => get('/songs?q=' + encodeURIComponent(q)),
  icons: (q: string): Promise<string[]> => get('/icons?q=' + encodeURIComponent(q)),
  icon: async (id: string) => (await call('GET', `/icons/${id}.svg`)).text(),
  speakers: (): Promise<Speaker[]> => get('/speakers'),
  scanSpeakers: (): Promise<Speaker[]> => post('/speakers/scan'),
  useSpeaker: (id: string): Promise<Speaker[]> => post('/speakers/use', { id }),
  settings: (): Promise<Settings> => get('/settings'),
  saveSettings: (settings: Settings) => call('PUT', '/settings', settings),
  iconUrl: (id: string) => `/api/icons/${id}.svg`,
  printUrl: (tag: string) => `/api${card(tag)}/print.3mf`,
}

export const svgUrl = (svg: string) => 'data:image/svg+xml,' + encodeURIComponent(svg)

/** Runs `search` once typing stops, and drops answers that arrive after a newer question. */
export function typeahead<T>(search: (q: string) => Promise<T>, done: (result: T) => void, failed: (e: Error) => void) {
  let timer: ReturnType<typeof setTimeout>
  let latest = 0
  return (q: string, wait = 300) => {
    const mine = ++latest
    clearTimeout(timer)
    timer = setTimeout(async () => {
      try {
        const result = await search(q)
        if (mine === latest) done(result)
      } catch (e) {
        if (mine === latest) failed(e as Error)
      }
    }, wait)
  }
}
