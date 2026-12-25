<script lang="ts">
  import { svgUrl } from './api'
  let { icon, primary, secondary }: { icon: string; primary: string; secondary: string } = $props()
</script>

<!-- Same proportions as the printed card: 60 x 80 mm, 40 mm icon. The icon is a mask, so it takes the card's colour. -->
<span class="card" style:background={primary} style:color={secondary}>
  <span class="border"></span>
  {#if icon}<span class="icon" style:mask-image={`url("${svgUrl(icon)}")`}></span>{/if}
</span>

<style>
  .card { display: block; position: relative; width: 100%; aspect-ratio: 3 / 4; container-type: inline-size; border-radius: 13.3% / 10%;
    box-shadow: 0 5px 0 rgb(43 42 76 / 0.26); }
  .border { position: absolute; inset: 5cqw; border: 2.67cqw solid currentColor; border-radius: 8.3cqw; }
  .icon { position: absolute; left: 16.7cqw; top: 33.3cqw; width: 66.7cqw; height: 66.7cqw; background: currentColor;
    mask: center / contain no-repeat; }
</style>
