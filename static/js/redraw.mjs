// Views are registered by app.mjs before any workflow starts.
export let paint;
export let paintControls;

export function bindRedraw(workspace, controls) {
  paint = workspace;
  paintControls = controls;
}
