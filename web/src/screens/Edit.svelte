<script lang="ts">
  import { onMount } from 'svelte'
  import { api, typeahead, type Card, type Song } from '../api'
  import CardFace from '../CardFace.svelte'
  import SongInfo from '../SongInfo.svelte'
  import SpotifyLogo from '../SpotifyLogo.svelte'
  type Props = { start: Card; isNew: boolean; go: (s: 'shelf') => void; fail: (e: unknown) => void }
  let { start, isNew, go, fail }: Props = $props()

  const COLORS = [
    ['Red and white', '#D23A20', '#FFFFFF'], ['Blue and white', '#1F6FD6', '#FFFFFF'], ['Green and white', '#167A4A', '#FFFFFF'],
    ['White and red', '#FFFFFF', '#D23A20'], ['Pink and navy', '#FFA8C5', '#2B2A4C'], ['Navy and yellow', '#2B2A4C', '#FFC52E'],
  ]

  // svelte-ignore state_referenced_locally
  let card = $state<Card>({ ...start })
  // svelte-ignore state_referenced_locally
  let choosingSong = $state(isNew)
  let songQuery = $state('')
  let songs = $state<Song[] | null>(null)
  let songProblem = $state('')
  let iconQuery = $state('')
  let icons = $state<string[] | null>(null)
  let picked = $state('')
  let saving = $state(false)
  // svelte-ignore state_referenced_locally
  let saved = $state(isNew ? '' : JSON.stringify(start))
  const changed = $derived(JSON.stringify(card) !== saved)
  const isColor = (primary: string, secondary: string) => card.primary === primary && card.secondary === secondary
  const ready = $derived(!!card.uri && !!card.name.trim() && !!card.icon)

  const findSongs = typeahead(api.songs, (r) => { songs = r; songProblem = '' }, (e) => { songs = null; songProblem = e.message })
  const findIcons = typeahead(api.icons, (r) => (icons = r), (e) => fail(e))

  onMount(() => {
    findIcons('', 0)
    if (!card.icon) pickIcon('cassetta:rocket')
  })

  function pickSong(s: Song) {
    if (!card.name || card.name === card.title) card.name = s.title
    Object.assign(card, s)
    choosingSong = false
    songQuery = ''
    songs = null
  }
  async function pickIcon(id: string) {
    try {
      card.icon = await api.icon(id)
      picked = id
    } catch (e) { fail(e) }
  }
  async function upload(e: globalThis.Event) {
    const file = (e.currentTarget as HTMLInputElement).files?.[0]
    if (!file) return
    const svg = await file.text()
    if (!svg.includes('<svg')) return fail(new Error("That file isn't an SVG."))
    card.icon = svg
    picked = ''
  }
  async function save() {
    saving = true
    try {
      await api.save(card)
      saved = JSON.stringify(card)
    } catch (e) { fail(e) }
    saving = false
  }
  async function remove() {
    if (!confirm(`Remove "${card.name}"? You can add the card again later.`)) return
    try { await api.remove(card.tag); go('shelf') } catch (e) { fail(e) }
  }
</script>

<main class="screen white">
  <div class="bar">
    <button class="pill" onclick={() => go('shelf')}>{changed ? 'Cancel' : 'Back'}</button>
    {#if saved && !changed}<button class="pill sun" onclick={() => api.play(card.tag).catch(fail)}>Play now</button>{/if}
  </div>

  <div class="top">
    <div class="preview"><CardFace {...card} /></div>
    <div class="group">
      <h1>{card.name || 'New card'}</h1>
    </div>
  </div>

  <section class="group">
    <h2><label for="song">Song</label></h2>
    {#if choosingSong}
      <!-- svelte-ignore a11y_autofocus -->
      <input id="song" class="field" type="search" autocomplete="off" autofocus placeholder="Search, or paste a link" bind:value={songQuery}
        oninput={() => { if (songQuery.trim()) findSongs(songQuery); else { findSongs('', 0); songProblem = '' } }} />
      {#if songProblem}<p role="alert">{songProblem}</p>{/if}
      {#if songs && songQuery.trim()}
        {#if songs.some((s) => s.uri.startsWith('spotify:'))}<SpotifyLogo />{/if}
        <ul class="list">
          {#each songs as s (s.uri)}
            <li>
              <SongInfo song={s} onpick={() => pickSong(s)} />
            </li>
          {:else}
            <li>Nothing found. Try fewer words.</li>
          {/each}
        </ul>
      {/if}
      {#if card.uri}<button class="pill" onclick={() => (choosingSong = false)}>Keep the current song</button>{/if}
    {:else}
      <SongInfo song={card}>
        <button id="song" class="pill change" onclick={() => (choosingSong = true)}>Change</button>
      </SongInfo>
    {/if}
  </section>

  {#if card.uri}
    <section class="group">
      <h2><label for="name">Name of the card</label></h2>
      <input id="name" class="field" maxlength="200" bind:value={card.name} />
    </section>
  {/if}

  <section class="group">
    <div class="bar middle">
      <h2><label for="icon">Icon</label></h2>
      <label class="pill upload">Upload an SVG<input type="file" accept=".svg,image/svg+xml" onchange={upload} /></label>
    </div>
    <input id="icon" class="field" type="search" autocomplete="off" placeholder="Search in English: dinosaur, train" bind:value={iconQuery} oninput={() => findIcons(iconQuery)} />
    {#if icons?.length}
      <div class="icons">
        {#each icons as id (id)}
          <button class={['icon', picked === id && 'on']} aria-label={id.split(':')[1].replaceAll('-', ' ')} aria-pressed={picked === id} onclick={() => pickIcon(id)}>
            <img src={api.iconUrl(id)} alt="" loading="lazy" />
          </button>
        {/each}
      </div>
    {:else if icons}<p>No icons match. Try another word.</p>{/if}
  </section>

  <section class="group">
    <h2>Colors</h2>
    <div class="icons">
      {#each COLORS as [name, primary, secondary]}
        <button class={['color', isColor(primary, secondary) && 'on']} aria-label={name} aria-pressed={isColor(primary, secondary)} onclick={() => Object.assign(card, { primary, secondary })}>
          <span style:background={primary}><i style:background={secondary}></i></span>
        </button>
      {/each}
    </div>
  </section>

  <div class="group bottom">
    {#if saved && !changed}
      <a class="big link" href={api.printUrl(card.tag)} download>Get print file</a>
      <p class="muted">Before printing, add a pause at 3.2 mm in Bambu Studio. When the printer stops, put the sticker in the round pocket and continue.</p>
      <button class="pill" onclick={remove}>Remove card</button>
    {:else}
      <button class="big" disabled={!ready || saving} onclick={save}>{saving ? 'Saving…' : 'Save card'}</button>
      {#if !card.uri}<p class="muted center">Pick a song to save the card.</p>{/if}
    {/if}
  </div>
</main>

<style>
  .top { display: flex; align-items: center; gap: 20px; }
  .preview { flex: 0 0 126px; }
  .sun { background: var(--sun); }
  .middle { align-items: center; }
  .icons { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; max-height: 236px; overflow-y: auto; padding: 3px; }
  .icon, .color { height: 52px; padding: 4px; border-radius: 14px; border: 3px solid transparent; background: var(--soft); display: grid; place-items: center; }
  .icon img { width: 30px; height: 30px; }
  .change { background: #fff; }
  .color { background: #fff; border-color: #d5d4e4; }
  .color span { width: 100%; height: 100%; border-radius: 7px; display: grid; place-items: center; }
  .color i { width: 14px; height: 14px; border-radius: 50%; }
  .on { border-color: var(--blue); }
  .upload { position: relative; cursor: pointer; }
  .upload input { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; }
  .upload:focus-within { outline: 3px solid var(--blue); outline-offset: 2px; }
  .bottom { margin-top: auto; }
  .link { display: grid; place-items: center; text-decoration: none; }
  .center { text-align: center; }
</style>
