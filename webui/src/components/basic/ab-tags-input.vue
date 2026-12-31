<script lang="ts" setup>
import AbInput from './ab-input.vue';
import AbTag from './ab-tag.vue';

// String list input: existing items show as removable ab-tags; Enter adds a new item
// (deduplicated, trimmed)
defineProps<{ ariaLabel?: string; placeholder?: string }>();
const model = defineModel<string[]>({ default: () => [] });
const draft = ref('');

function add() {
  const value = draft.value.trim();
  if (value && !model.value.includes(value))
    model.value = [...model.value, value];
  draft.value = '';
}

// Enter during IME composition confirms the candidate and adds no tag
function onEnter(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  add();
}
</script>

<template>
  <div class="ab-tags-input">
    <div v-if="model.length" class="ab-tags-input__list">
      <AbTag
        v-for="tag in model"
        :key="tag"
        closable
        @close="model = model.filter((t) => t !== tag)"
      >
        {{ tag }}
      </AbTag>
    </div>
    <AbInput
      v-model="draft"
      :aria-label="ariaLabel"
      :placeholder="placeholder"
      @keydown.enter.prevent="onEnter"
      @focusout="add"
    />
  </div>
</template>

<style lang="scss" scoped>
.ab-tags-input {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.ab-tags-input__list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
