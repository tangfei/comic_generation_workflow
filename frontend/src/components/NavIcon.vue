<script setup lang="ts">
defineProps<{ name: string }>()
const paths: Record<string, string> = {
  overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  projects: 'M3 6h7l2 2h9v12H3z',
  tasks: 'M8 5h12 M8 12h12 M8 19h12 M3 5h1 M3 12h1 M3 19h1',
  novel: 'M4 3h12l4 4v14H4z M8 10h8 M8 14h8 M8 18h5',
  chapters: 'M4 4h16v16H4z M9 4v16 M9 10h11 M9 15h11',
  characters: 'M16 7a4 4 0 1 1-8 0a4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2',
  storyboard: 'M3 4h18v16H3z M3 11h18 M12 4v7 M9 11v9',
  exports: 'M12 3v12 M7 10l5 5 5-5 M4 17v4h16v-4',
  styles: 'M4 20l3-7 10-10 4 4-10 10z M7 13l4 4',
  editor: 'M4 5h16 M4 12h16 M4 19h16 M8 2v6 M16 9v6 M10 16v6',
  workflows: 'M3 3h6v6H3z M15 15h6v6h-6z M9 6h9v9 M6 9v9h9',
  studio: 'M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z',
  logs: 'M4 4h16v16H4z M7 8l3 3-3 3 M12 15h5',
  settings: 'M4 5h16 M4 12h16 M4 19h16 M8 2v6 M16 9v6 M10 16v6',
}
</script>
<template>
  <svg
    viewBox="0 0 24 24"
    width="19"
    height="19"
    fill="none"
    stroke="currentColor"
    stroke-width="1.65"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="paths[name] || paths.overview" />
  </svg>
</template>
