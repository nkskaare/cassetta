<script lang="ts">
  import { onMount } from 'svelte'
  import { api } from '../api'
  let { simulated, go, fail }: { simulated: boolean; go: (s: 'shelf') => void; fail: (e: unknown) => void } = $props()

  onMount(() => {
    // Scan mode runs out by itself, so keep it alive while this screen is open.
    const keep = () => api.scan(true).catch(fail)
    keep()
    const timer = setInterval(keep, 60_000)
    return () => { clearInterval(timer); api.scan(false).catch(() => {}) }
  })
</script>

<main class="screen blue">
  <div class="bar"><button class="pill" onclick={() => go('shelf')}>Cancel</button></div>
  <div class="middle">
    <div aria-hidden="true">
      <div class="card">?</div>
      <div class="box"></div>
    </div>
    <h1>Put the card on Cassetta</h1>
    <p>Not printed yet? Use the loose sticker.</p>
  </div>
  {#if simulated}
    <button class="big test" onclick={() => api.tap().catch(fail)}>Test mode: tap a new card</button>
  {/if}
</main>

<style>
  .blue { background: var(--blue); color: #fff; }
  .middle { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 14px; text-align: center; }
  .card { width: 120px; height: 160px; margin: auto; border-radius: 18px; background: #fff; color: var(--blue); outline: 4px dashed var(--blue); outline-offset: -13px;
    display: grid; place-items: center; font: 600 60px Fredoka, sans-serif; animation: hop 0.7s ease-in-out infinite alternate; }
  .box { width: 240px; height: 70px; margin: 14px auto 20px; border-radius: 22px; background: var(--ink); }
  .test { background: none; border: 3px dashed #fff; }
</style>
