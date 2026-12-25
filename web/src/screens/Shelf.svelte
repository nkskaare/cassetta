<script lang="ts">
  import { api, type Card, type State } from '../api'
  import CardFace from '../CardFace.svelte'
  type Props = {
    cassetta: State; loaded: boolean; nowCard?: Card
    edit: (tag: string) => void; go: (s: 'scan' | 'speakers' | 'settings' | 'playing') => void; fail: (e: unknown) => void
  }
  let { cassetta, loaded, nowCard, edit, go, fail }: Props = $props()
  const isOn = (card: Card) => cassetta.on_reader === card.tag
</script>

<main class="screen">
  <div class="bar">
    <h1>Our cards</h1>
    <div class="links">
      <button class="pill" onclick={() => go('speakers')}>Speakers</button>
      <button class="pill gear" aria-label="Settings" onclick={() => go('settings')}>
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true">
          <path d="M4 7H20M4 17H20" /><circle cx="9" cy="7" r="3" fill="var(--soft)" /><circle cx="15" cy="17" r="3" fill="var(--soft)" />
        </svg>
      </button>
    </div>
  </div>

  {#if cassetta.cards.length}
    <p>Pick a card to change its song.</p>
    <div class="shelf">
      {#each cassetta.cards as card (card.tag)}
        <button class="slot" onclick={() => edit(card.tag)}>
          <CardFace {...card} />
          <span>{card.name}</span>
        </button>
      {/each}
    </div>
  {:else if loaded}
    <p class="empty">No cards yet. Add one and give it a song.</p>
  {/if}

  <div class="bottom">
    {#if nowCard && cassetta.status !== 'idle'}
      <button class="big now" onclick={() => go('playing')}>{cassetta.status === 'paused' ? 'Paused' : 'Playing'}: {nowCard.name}</button>
    {/if}
    <button class="big" onclick={() => go('scan')}>Add a new card</button>

    {#if cassetta.simulated && cassetta.cards.length}
      <section class="test">
        <h2>Test mode: put a card on Cassetta, or take it off</h2>
        <div class="taps">
          {#each cassetta.cards as card (card.tag)}
            <button class={['pill', isOn(card) && 'on']} aria-pressed={isOn(card)}
              onclick={() => (isOn(card) ? api.lift() : api.tap(card.tag)).catch(fail)}>{card.name}</button>
          {/each}
        </div>
      </section>
    {/if}
  </div>
</main>

<style>
  .links { display: flex; gap: 8px; }
  .gear { width: 44px; padding: 0; }
  .shelf { display: grid; grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); gap: 20px 14px; }
  .slot { background: none; padding: 0; display: flex; flex-direction: column; gap: 10px; font-weight: 800; font-size: 14px; line-height: 1.2; overflow-wrap: anywhere; }
  .slot > span:last-child { width: 100%; }
  .empty { margin-block: auto; text-align: center; font-size: 20px; }
  .bottom { margin-top: auto; display: flex; flex-direction: column; gap: 12px; }
  .now { background: #fff; color: var(--ink); }
  .test { border: 3px dashed var(--ink); border-radius: 20px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
  .taps { display: flex; flex-wrap: wrap; gap: 8px; }
  .taps .pill { background: #fff; }
  .taps .on { background: var(--ink); color: #fff; }
</style>
