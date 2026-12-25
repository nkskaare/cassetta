<script lang="ts">
  // Spotify's rules: artwork uncropped with 4px corners and nothing on top, titles exactly
  // as Spotify wrote them and readable in full, and a link back next to them.
  // https://developer.spotify.com/documentation/design
  import type { Snippet } from 'svelte'
  import type { Song } from './api'
  import SpotifyLogo from './SpotifyLogo.svelte'
  let { song, onpick, children }: { song: Song; onpick?: () => void; children?: Snippet } = $props()

  const link = $derived(song.uri.startsWith('spotify:') ? 'https://open.spotify.com/' + song.uri.split(':').slice(1).join('/') : '')
</script>

{#snippet info()}
  {#if song.artwork}<img src={song.artwork} alt="" width="48" height="48" />{/if}
  <span class="text"><span>{song.title}</span><small>{song.subtitle}</small></span>
{/snippet}

<div class="song">
  {#if onpick}<button class="info" onclick={onpick}>{@render info()}</button>{:else}<div class="info">{@render info()}</div>{/if}
  {#if link && !onpick}<SpotifyLogo />{/if}
  {#if link}<a href={link} target="_blank" rel="noreferrer">Open Spotify</a>{/if}
  {@render children?.()}
</div>

<style>
  .song { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; min-height: 60px; padding: 6px 12px; border-radius: 16px; background: var(--soft); color: var(--ink); text-align: left; }
  .info { flex: 1 1 210px; min-width: 0; min-height: 48px; padding: 0; background: none; display: flex; align-items: center; gap: 12px; text-align: left; }
  .text { min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; line-height: 1.25; }
  small { font-size: 14px; color: var(--muted); }
  img { flex: none; border-radius: 4px; object-fit: contain; }
  a { flex: none; padding: 12px 0; font-size: 14px; color: var(--ink); }
</style>
