<script lang="ts">
  import { onMount } from 'svelte'
  import { api, type Card, type Event, type State } from './api'
  import Edit from './screens/Edit.svelte'
  import Playing from './screens/Playing.svelte'
  import Scan from './screens/Scan.svelte'
  import Settings from './screens/Settings.svelte'
  import Shelf from './screens/Shelf.svelte'
  import Speakers from './screens/Speakers.svelte'

  type Screen = { name: 'shelf' | 'scan' | 'speakers' | 'settings' | 'playing' } | { name: 'edit'; card: Card; isNew: boolean }

  let cassetta = $state<State>({ cards: [], status: 'idle', now: null, on_reader: null, simulated: false })
  let screen = $state<Screen>({ name: 'shelf' })
  let problem = $state('')
  let loaded = $state(false)
  let restarting = $state(false)
  const nowCard = $derived(cassetta.cards.find((c) => c.tag === cassetta.now))

  const fail = (e: unknown) => (problem = (e as Error).message)
  const refresh = async () => {
    try {
      cassetta = await api.state()
      loaded = true
    } catch (e) { fail(e) }
  }
  const go = (name: 'shelf' | 'scan' | 'speakers' | 'settings' | 'playing') => { problem = ''; screen = { name } }

  function edit(tag: string) {
    problem = ''
    const card = cassetta.cards.find((c) => c.tag === tag)
    screen = card
      ? { name: 'edit', isNew: false, card: { ...card } }
      : { name: 'edit', isNew: true, card: { tag, name: '', uri: '', title: '', subtitle: '', artwork: '', icon: '', primary: '#1F6FD6', secondary: '#FFFFFF' } }
  }

  function on(event: Event) {
    if (event.type === 'playback') {
      cassetta.status = event.status
      cassetta.now = event.tag
      if (event.status === 'playing' && screen.name === 'shelf') go('playing')
    } else if (event.type === 'scanned' && screen.name === 'scan') edit(event.tag)
    else if (event.type === 'unknown_tag' && (screen.name === 'shelf' || screen.name === 'playing')) edit(event.tag)
    else if (event.type === 'reader') cassetta.on_reader = event.tag
    else if (event.type === 'problem') problem = event.message
    else if (event.type === 'cards') refresh()
  }

  onMount(() => {
    const source = new EventSource('/api/events')
    source.onopen = () => { // also after a lost connection, to catch up
      refresh()
      if (restarting) { restarting = false; go('shelf') }
    }
    source.onmessage = (m) => on(JSON.parse(m.data))
    source.onerror = () => { if (!loaded) problem = "Can't reach Cassetta. Is it turned on?" }
    return () => source.close()
  })
</script>

{#if problem}
  <div class="problem" role="alert">
    <span>{problem}</span>
    <button class="pill" onclick={() => (problem = '')}>OK</button>
  </div>
{/if}

{#if screen.name === 'shelf'}
  <Shelf {cassetta} {loaded} {nowCard} {edit} {go} {fail} />
{:else if screen.name === 'scan'}
  <Scan simulated={cassetta.simulated} {go} {fail} />
{:else if screen.name === 'speakers'}
  <Speakers {go} {fail} />
{:else if screen.name === 'settings'}
  <Settings bind:restarting {go} {fail} />
{:else if screen.name === 'playing' && nowCard}
  <Playing card={nowCard} {cassetta} {go} {fail} />
{:else if screen.name === 'edit'}
  {#key screen.card.tag}
    <Edit start={screen.card} isNew={screen.isNew} {go} {fail} />
  {/key}
{:else}
  <Shelf {cassetta} {loaded} {nowCard} {edit} {go} {fail} />
{/if}

<style>
  .problem { position: fixed; z-index: 1; inset: 12px 12px auto; max-width: 560px; margin: auto; padding: 12px 12px 12px 18px; border-radius: 18px;
    background: var(--ink); color: #fff; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
</style>
