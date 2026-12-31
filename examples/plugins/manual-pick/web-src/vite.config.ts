// Vite library-mode template for frontend plugin components.
//
// Copy this directory into the plugin root (e.g. my-plugin/web-src/), point the
// link: path of @autobangumi/plugin-ui in package.json to webui/packages/plugin-ui,
// then run `pnpm install && pnpm build`. The output is written to the plugin's
// web/index.js; declare it in the manifest as `entry = "web/index.js"`.
//
// The output must be a single self-contained ES module: the browser cannot resolve
// bare module names, and the CSP (script-src 'self') allows neither inline scripts
// such as import maps nor remote scripts, so all dependencies are bundled and
// nothing is marked external.
import { defineConfig } from 'vite';

export default defineConfig({
  build: {
    lib: {
      entry: 'src/index.ts',
      formats: ['es'],
      fileName: () => 'index.js',
    },
    outDir: '../web',
    emptyOutDir: true,
  },
});
