<script lang="ts">
  import { onMount } from 'svelte'
  import { api, type Speaker } from '../api'
  let { go, fail }: { go: (s: 'shelf') => void; fail: (e: unknown) => void } = $props()

  const KIND = { bluetooth: 'Bluetooth', usb: 'USB', hdmi: 'HDMI', builtin: 'Built in', other: 'Other' }
  let speakers = $state<Speaker[]>([])
  let busy = $state('loading') // '', 'loading', 'scan' or the ID being connected

  async function run(what: string, work: () => Promise<Speaker[]>) {
    busy = what
    try { speakers = await work() } catch (e) { fail(e) }
    busy = ''
  }
  onMount(() => { run('loading', api.speakers) })
</script>

<main class="screen white">
  <div class="bar"><button class="pill" onclick={() => go('shelf')}>Back</button></div>
  <h1>Where should music play?</h1>
  <ul class="list">
    {#each speakers as s (s.id)}
      <li>
        <button class={['row', s.active && 'on']} aria-pressed={s.active} disabled={busy !== '' && busy !== s.id} onclick={() => run(s.id, () => api.useSpeaker(s.id))}>
          <span class="text"><span>{s.name}</span><small>{KIND[s.kind]}{s.known ? '' : ', new'}</small></span>
          <span>{busy === s.id ? 'Connecting…' : s.active ? 'Playing here' : s.known ? 'Use' : 'Connect'}</span>
        </button>
      </li>
    {/each}
  </ul>
  {#if !speakers.length && !busy}<p>No speakers yet. Look for one below.</p>{/if}
  <p class="muted">For a new Bluetooth speaker, put it in pairing mode first.</p>
  <button class="big" disabled={busy !== ''} onclick={() => run('scan', api.scanSpeakers)}>
    {busy === 'scan' ? 'Looking…' : 'Find Bluetooth speakers'}
  </button>
</main>
