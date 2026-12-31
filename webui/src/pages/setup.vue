<script lang="ts" setup>
definePage({
  name: 'Setup',
});

const setupStore = useSetupStore();
const { currentStep, currentStepIndex } = storeToRefs(setupStore);
const { steps } = setupStore;
</script>

<template>
  <div class="page-setup">
    <wizard-container
      :current-step="currentStepIndex"
      :total-steps="steps.length"
    >
      <!-- The transition is on a wrapper without scoped transition: the step root .container-card's
           scoped transition would override the global .page-* rules -->
      <Transition name="page" mode="out-in">
        <div :key="currentStep">
          <wizard-step-welcome v-if="currentStep === 'welcome'" />
          <wizard-step-account v-else-if="currentStep === 'account'" />
          <wizard-step-downloader v-else-if="currentStep === 'downloader'" />
          <wizard-step-rss v-else-if="currentStep === 'rss'" />
          <wizard-step-notification
            v-else-if="currentStep === 'notification'"
          />
          <wizard-step-review v-else-if="currentStep === 'review'" />
        </div>
      </Transition>
    </wizard-container>
  </div>
</template>

<style lang="scss" scoped>
.page-setup {
  // Top-aligned: steps differ in height, so centering would make the progress bar jump per step; scrollable when taller than the viewport
  min-height: 100dvh;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: clamp(24px, 12vh, 120px) 0 24px;
  background: var(--color-bg);
}
</style>
