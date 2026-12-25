<script lang="ts">
  import SongInfo from '../SongInfo.svelte'
  import { api, svgUrl, type Card, type State } from '../api'
  let { card, cassetta, go, fail }: { card: Card; cassetta: State; go: (s: 'shelf') => void; fail: (e: unknown) => void } = $props()
  const status = $derived(cassetta.status)
  const onReader = $derived(cassetta.on_reader === card.tag)
  const label = $derived({ playing: 'Now playing', paused: 'Paused', idle: 'All done' }[status])
  const press = () => (status === 'playing' ? api.pause() : status === 'paused' ? api.resume() : api.play(card.tag)).catch(fail)
</script>

<main class="screen" style:background={card.primary} style:color={card.secondary}>
  <div class="bar">
    <button class="pill" style:background={card.secondary} style:color={card.primary} onclick={() => go('shelf')}>All cards</button>
  </div>
  <div class="middle">
    <div class={['icon', status === 'playing' && 'hop']} style:mask-image={`url("${svgUrl(card.icon)}")`}></div>
    <p>{label}</p>
    <h1>{card.name}</h1>
  </div>
  <SongInfo song={card} />
  <button class="big" style:background={card.secondary} style:color={card.primary} onclick={press}>
    {status === 'playing' ? 'Pause' : status === 'paused' ? 'Play' : 'Play again'}
  </button>
  {#if cassetta.simulated}
    <button class="test" onclick={() => (onReader ? api.lift() : api.tap(card.tag)).catch(fail)}>
      Test mode: {onReader ? 'take the card off' : 'put the card on'}
    </button>
  {/if}
</main>

<style>
  .middle { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; text-align: center; font-size: 20px; }
  h1 { font-size: 40px; }
  .icon { width: min(270px, 65vw); aspect-ratio: 1; margin-bottom: 28px; background: currentColor; mask: center / contain no-repeat; }
  .test { min-height: 52px; border: 3px dashed currentColor; border-radius: 20px; background: none; }
  .hop { animation: hop 0.5s ease-in-out infinite alternate; }
  .big { min-height: 84px; border-radius: 28px; font-size: 30px; }
</style>
