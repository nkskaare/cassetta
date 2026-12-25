<script lang="ts">
  import { onMount } from 'svelte'
  import { api, type Settings } from '../api'
  type Props = { restarting: boolean; go: (s: 'shelf') => void; fail: (e: unknown) => void }
  let { restarting = $bindable(), go, fail }: Props = $props()

  const GROUPS = [
    { key: 'reader', title: 'Card reader', options: [['simulated', 'Pretend', 'Test buttons in this app'], ['pn532', 'PN532', 'The real reader, on the Raspberry Pi']] },
    { key: 'music', title: 'Music', options: [['simulated', 'Pretend', 'Demo songs, no sound'], ['spotify', 'Spotify', 'Real songs, played by Soloist']] },
    { key: 'speakers', title: 'Speakers', options: [['simulated', 'Pretend', 'Made-up speakers'], ['system', 'Real', "This computer's own and Bluetooth"]] },
  ] as const

  let saved = $state<Settings>()
  let chosen = $state<Settings>()
  const changed = $derived(GROUPS.some(({ key }) => saved?.[key] !== chosen?.[key]))

  onMount(async () => {
    try {
      saved = await api.settings()
      chosen = { ...saved }
    } catch (e) { fail(e) }
  })

  // The app goes back to the cards once Cassetta answers again.
  $effect(() => {
    if (!restarting) return
    const timer = setTimeout(() => {
      restarting = false
      fail(new Error("Cassetta didn't come back. Check the computer it runs on."))
    }, 30_000)
    return () => clearTimeout(timer)
  })

  async function save() {
    if (!chosen) return
    restarting = true
    try { await api.saveSettings(chosen) } catch (e) { restarting = false; fail(e) }
  }
</script>

<main class="screen white">
  <div class="bar"><button class="pill" disabled={restarting} onclick={() => go('shelf')}>Back</button></div>
  <h1>Settings</h1>
  {#if chosen}
    {#each GROUPS as { key, title, options } (key)}
      <div class="group" role="group" aria-labelledby={key}>
        <h2 id={key}>{title}</h2>
        {#each options as [value, name, about] (value)}
          <button class={['row', chosen[key] === value && 'on']} aria-pressed={chosen[key] === value} disabled={restarting}
            onclick={() => (chosen = { ...chosen!, [key]: value })}>
            <span class="text"><span>{name}</span><small>{about}</small></span>
            {#if chosen[key] === value}<span aria-hidden="true">✓</span>{/if}
          </button>
        {/each}
      </div>
    {/each}
    <p class="muted">Saving restarts Cassetta, which takes a few seconds.</p>
    <button class="big" disabled={!changed || restarting} onclick={save}>{restarting ? 'Restarting…' : 'Save and restart'}</button>
  {/if}
</main>
