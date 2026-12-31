import { router } from './index';

// setup.ts mocks vue-router globally; restore the real module here
vi.unmock('vue-router');

describe('router', () => {
  it('should register file-based routes when the module loads', () => {
    expect(router.getRoutes().length).toBeGreaterThan(0);
  });
});
